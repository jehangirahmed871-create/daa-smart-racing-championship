"""Four racers sharing one track, clock, event queue and pickup inventory."""
from dataclasses import dataclass
from graph import Navigator, loadGraph
from race.clock import road_arrival
from race.engine import Race
from race.events import EventQueue
from race.opponents import Advice, RacingLines, advise
from race.resources import (STOP_SECONDS, TANK, FUEL_SCALE, Traversal,
                            available_purchase, fuel_detour)


@dataclass(frozen=True)
class Decision:
    edge: int | None = None
    purchase: int = 0
    reason: str = ""
    detour_cost: int = 0
    recovery: tuple = ()
    advice: Advice | None = None


class Driver(Race):
    def __init__(self, grid, racer_id, strategy):
        super().__init__(grid.nav, grid.laps, grid.limit, on_step=grid.on_step)
        self.events = grid.events
        self.grid = grid
        self.id = racer_id
        self.strategy = strategy
        self.remaining_budget = grid.budget
        self.recovery = ()
        self.recovery_version = -1

    def _emit(self, op, **fields):
        super()._emit(op, racer=self.id, strategy=self.strategy, **fields)

    def decide(self, nav):
        graph = nav.graph
        current = self.current_vertex
        if self.returning:
            target = graph.start_id
        elif self.checkpoint_index < len(self.checkpoints):
            target = self.checkpoints[self.checkpoint_index].id
        else:
            target = graph.finish_id
        buy = available_purchase(graph, current, self.fuel_ticks, self._bought_here)
        if self.strategy != "player" and buy and self.fuel_ticks < TANK // 4:
            return Decision(purchase=buy, reason="fuel below 25%")
        if self.recovery and graph.version == self.recovery_version:
            return Decision(self.recovery[0], buy, "fuel recovery", recovery=self.recovery)
        reason = self.strategy
        if self.strategy == "player":
            path = (nav.shortestPath(current, target) if self.returning else nav.planRoute(self))
            if not path.edges:
                return Decision(reason="no reachable route")
            tail = []
            if path.found and (self.returning or len(self.lap_times) + 1 < self.laps):
                if not self.returning:
                    tail.extend(nav.shortestPath(graph.finish_id, graph.start_id).edges)
                tail.extend(nav.planRouteFrom(graph.start_id).edges)
            advice = advise(self, nav, self.grid.lines, path.edges, self.remaining_budget,
                            self.grid.planner, tail)
            if advice.fuel_plan is not None:
                return Decision(advice.edges[0], advice.fuel_plan.purchases[0],
                                "resource plan", advice.first_detour_cost, advice=advice)
            eid = path.edges[0]
        elif self.strategy == "minDistance":
            path = nav.shortestPath(current, target, preset="Distance")
            if not path.edges:
                return Decision(reason="no reachable route")
            eid = path.edges[0]
        else:
            eid = self.grid.lines.authored_edge(graph, current, self.strategy)
            if eid is None:
                if current in self.grid.lines.main or current in self.grid.lines.continuation:
                    return Decision(reason="authored road unavailable")
                # Rejoin the course after a fuel recovery detour.
                path = nav.shortestPath(current, target)
                if not path.edges:
                    return Decision(reason="no reachable route")
                eid = path.edges[0]
        trip = Traversal.enter(graph.edge(eid), 0)
        if trip.fuel_used(trip.duration) <= self.fuel_ticks:
            return Decision(eid, reason=reason)
        # Emergency recovery is identical across strategies, including a stop
        # above the routine 25% threshold when the next road cannot be entered.
        recovery = fuel_detour(graph, current, target, self.fuel_ticks, self._bought_here)
        if recovery:
            return Decision(recovery[0], buy, "fuel recovery", recovery=tuple(recovery))
        return Decision(reason="insufficient fuel")

    def _leg(self, nav, now):
        # Race._recovery_time probes this same decision on future track snapshots.
        if self.strategy == "player" and self.grid.manual_player:
            # The human can boost. Check the legal route with the boost still
            # active at the previewed time, as in the single-racer simulation.
            return super()._leg(nav, now)
        decision = self.decide(nav)
        return ([decision] if decision.edge is not None or decision.purchase else []), decision.reason


@dataclass
class Action:
    kind: str
    due: float
    edge: int | None = None
    trip: Traversal | None = None
    start: float = 0
    purchase: int = 0


class GridRace:
    def __init__(self, circuit, laps=2, time_limit=None, planner="dp", budget=10,
                 on_step=None, manual_player=False):
        if planner not in ("dp", "greedy") or type(budget) is not int or budget < 0:
            raise ValueError("Choose dp or greedy and a nonnegative integer budget")
        self.nav = Navigator(loadGraph(circuit))
        self.lines = RacingLines(self.nav.graph, circuit["racing"])
        self.events = EventQueue(self.nav)
        for event in circuit.get("events", []):
            self.events.schedule(**event)
        self.laps, self.limit = laps, time_limit
        self.planner, self.budget, self.on_step = planner, budget, on_step
        self.cars = [Driver(self, i, s) for i, s in enumerate(
            ("player", "fixedRoute", "shortcut", "minDistance"))]
        self.limit = self.cars[0].time_limit
        self.now = 0.0
        self.actions = {}
        self.manual_player = manual_player
        self.awaiting_player = False
        self._processed_time = False

    def choose_road(self, edge_id):
        """Commit the human driver's next road at a paused intersection."""
        if not self.awaiting_player:
            raise ValueError("Player is not choosing a road")
        car = self.cars[0]
        edge = self.nav.graph.edge(edge_id)
        if edge.is_blocked or not edge.can_leave(car.current_vertex):
            raise ValueError("Road is closed or has the wrong direction")
        trip = Traversal.enter(edge, car.boost_remaining)
        if trip.fuel_used(trip.duration) > car.fuel_ticks:
            raise ValueError("Insufficient fuel")
        car._emit("depart", edge=edge.id, reason="player")
        self.actions[0] = Action("drive", road_arrival(self.now, trip.duration),
                                 edge.id, trip, self.now)
        self.awaiting_player = False

    def player_refuel(self):
        if not self.awaiting_player:
            raise ValueError("Player is not at an intersection")
        car = self.cars[0]
        amount = available_purchase(self.nav.graph, car.current_vertex,
                                    car.fuel_ticks, car._bought_here)
        if not amount:
            raise ValueError("No fuel available here")
        self.actions[0] = Action("pit", self.now + STOP_SECONDS, purchase=amount)
        self.awaiting_player = False

    def player_nitro(self):
        if not self.awaiting_player:
            raise ValueError("Player is not at an intersection")
        self.cars[0].activate_nitro()

    def player_wait(self):
        """Wait until a scheduled change or boost expiry permits progress."""
        if not self.awaiting_player:
            raise ValueError("Player is not at an intersection")
        car = self.cars[0]
        due = car._recovery_time()
        if due is None:
            if car._leg(self.nav, self.now)[0]:
                raise ValueError("No change to wait for. You can drive or refuel.")
            car._end("DNF", "no recoverable route")
        else:
            car._emit("wait", until=due, reason="player")
            self.actions[0] = Action("wait", due)
        self.awaiting_player = False

    def _dispatch(self, car):
        decision = car.decide(self.nav)
        if self.on_step and decision.advice:
            a = decision.advice
            car._emit("advice", method=self.planner, pickups=a.pickups, detour_seconds=a.cost,
                      benefit=a.benefit, planned_stop_seconds=a.fuel_plan.stop_time,
                      purchase_now=decision.purchase / FUEL_SCALE)
        if decision.purchase:
            self.actions[car.id] = Action("pit", self.now + STOP_SECONDS, purchase=decision.purchase)
        elif decision.edge is None:
            due = car._recovery_time()
            if due is None:
                car._end("DNF", decision.reason)
                return
            car._emit("wait", until=due, reason=decision.reason)
            self.actions[car.id] = Action("wait", due)
        else:
            edge = self.nav.graph.edge(decision.edge)
            trip = Traversal.enter(edge, car.boost_remaining)
            if edge.is_blocked or not edge.can_leave(car.current_vertex) or trip.fuel_used(trip.duration) > car.fuel_ticks:
                raise ValueError("Driver chose an illegal departure")
            car.recovery = decision.recovery[1:]
            car.recovery_version = self.nav.graph.version
            car.remaining_budget -= decision.detour_cost
            car._emit("depart", edge=edge.id, reason=decision.reason)
            self.actions[car.id] = Action("drive", road_arrival(self.now, trip.duration),
                                          edge.id, trip, self.now)

    def _complete(self, car, action):
        if action.kind == "drive":
            before = len(car.lap_times)
            car._arrive(car.graph.edge(action.edge), action.trip.fuel_used(action.trip.duration))
            if len(car.lap_times) != before:
                car.remaining_budget = self.budget
        elif action.kind == "pit":
            car.fuel_ticks += action.purchase
            car._bought_here = True
            car._emit("refuel", purchased=action.purchase / FUEL_SCALE, fuel=car.fuel)

    def step(self):
        """Advance to the next decision or scheduled change for an interactive UI."""
        if self.awaiting_player:
            return
        if not self._processed_time:
            for batch in self.events.batches_until(self.now):
                if self.on_step:
                    self.on_step(dict(time=batch[0].at, op="events", batch=batch))
            for car in self.cars:  # lower ID wins simultaneous pickup arrivals
                if car.result is None:
                    car.elapsed = self.now
                action = self.actions.get(car.id)
                if action and action.due == self.now:
                    self._complete(car, self.actions.pop(car.id))
            self._processed_time = True
        for car in self.cars:
            if car.result is not None:
                continue
            action = self.actions.get(car.id)
            if self.now == self.limit:
                if action and action.kind == "drive":
                    car.fuel_ticks -= action.trip.fuel_used(self.now - action.start)
                car._end("DNF", "time limit")
                self.actions.pop(car.id, None)
            elif action is None:
                if self.manual_player and car.id == 0:
                    self.awaiting_player = True
                else:
                    self._dispatch(car)
        if self.awaiting_player:
            return
        if self.actions:
            times = [a.due for a in self.actions.values()]
            times.extend(t for t in (self.events.next_time, self.limit) if t is not None)
            self.now = min(times)
            self._processed_time = False

    def run(self):
        if self.manual_player:
            raise ValueError("Interactive races advance with step() and player commands")
        while not self.complete:
            self.step()
        return self.race_order()

    @property
    def complete(self):
        return all(car.result is not None for car in self.cars)

    @property
    def has_progress(self):
        return any(car.checkpoint_index or car.lap_times or car.result is not None for car in self.cars)

    def race_order(self):
        """Classify finishers, then running cars by progress, then DNFs."""
        def position(car):
            if car.result is not None and car.result.status == "finished":
                return (0, car.result.elapsed, car.id)
            group = 1 if car.result is None else 2
            return (group, -len(car.lap_times), -car.checkpoint_index, car.elapsed, car.id)

        return sorted(self.cars, key=position)
