"""Single-racer simulation on a live Navigator, with one shared simulated clock."""
from copy import deepcopy
from dataclasses import dataclass

from graph import FUEL_STATION, NITRO_PICKUP, Navigator
from race.clock import road_arrival, timestamp
from race.events import EventQueue
from race.resources import (
    BOOST_SECONDS, FUEL_SCALE, INITIAL_NITRO, MAX_NITRO, STOP_SECONDS, TANK,
    Traversal, available_purchase, can_drive, fuel_detour, purchase_ticks,
)


@dataclass(frozen=True)
class RaceResult:
    status: str
    elapsed: float
    lap_times: tuple[float, ...]
    vertex: int
    reason: str = ""


class Race:
    def __init__(self, navigator: Navigator, laps=2, time_limit=None, *, on_step=None):
        self.nav = navigator
        self.graph = navigator.graph
        if self.graph.start_id is None or self.graph.finish_id is None:
            raise ValueError("Circuit requires Start and Finish")
        if type(laps) is not int or laps < 1:
            raise ValueError("laps must be a positive integer")
        self.laps = laps
        self.time_limit = timestamp(time_limit) if time_limit is not None else None
        self.current_vertex = self.graph.start_id
        self.checkpoints = self.graph.checkpoints()
        self.checkpoint_index = 0
        self._credit_checkpoint()
        self.returning = False
        self.elapsed = 0.0
        self.lap_start = 0.0
        self.lap_times = []
        self.result = None
        self.events = EventQueue(navigator)
        self.on_step = on_step
        self.fuel_ticks = TANK
        self.nitro_charges = INITIAL_NITRO
        self._boost_until = 0.0
        self._bought_here = False

    @property
    def fuel(self):
        return self.fuel_ticks / FUEL_SCALE

    @property
    def boost_remaining(self):
        return max(0.0, self._boost_until - self.elapsed)

    @property
    def next_checkpoint(self):
        if self.checkpoint_index < len(self.checkpoints):
            return self.checkpoints[self.checkpoint_index].checkpoint_order
        return self.checkpoints[-1].checkpoint_order + 1 if self.checkpoints else 1

    def _end(self, status, reason=""):
        self.result = RaceResult(status, self.elapsed, tuple(self.lap_times),
                                 self.current_vertex, reason)
        self._emit(status, reason=reason)

    def _emit(self, op, **fields):
        if self.on_step is not None:
            self.on_step(dict(time=self.elapsed, op=op, vertex=self.current_vertex, **fields))

    def _advance_to(self, end):
        end = timestamp(end)
        until = min(end, self.time_limit) if self.time_limit is not None else end
        for batch in self.events.batches_until(until):
            self.elapsed = batch[0].at
            self._emit("events", batch=batch)
        self.elapsed = until
        return until == end

    def _before_action(self):
        if self.result is not None:
            raise ValueError("Race has ended")
        self._advance_to(self.elapsed)

    def activate_nitro(self):
        self._before_action()
        if self.boost_remaining or self.nitro_charges == 0:
            raise ValueError("Nitro requires an unused charge and an inactive boost")
        self.nitro_charges -= 1
        self._boost_until = timestamp(self.elapsed + BOOST_SECONDS)
        self._emit("boost", until=self._boost_until)

    def refuel(self, units=None):
        """Buy once per station visit. A timed-out stop delivers no fuel."""
        self._before_action()
        vertex = self.graph.vertex(self.current_vertex)
        if vertex.type != FUEL_STATION or not vertex.active:
            raise ValueError("Refuelling requires an active fuel station")
        limit = available_purchase(self.graph, vertex.id, self.fuel_ticks, self._bought_here)
        amount = limit if units is None else purchase_ticks(units)
        if amount > limit:
            raise ValueError("Purchase exceeds available tank space or this visit's allowance")
        if amount == 0:
            return 0.0
        if not self._advance_to(self.elapsed + STOP_SECONDS):
            self._end("DNF", "time limit")
            return 0.0
        self._bought_here = True
        self.fuel_ticks += amount
        self._emit("refuel", purchased=amount / FUEL_SCALE, fuel=self.fuel)
        return amount / FUEL_SCALE

    def _credit_checkpoint(self):
        if (self.checkpoint_index < len(self.checkpoints)
                and self.current_vertex == self.checkpoints[self.checkpoint_index].id):
            self.checkpoint_index += 1

    def move(self, edge_id):
        """Take a legal road. A timeout mid-road leaves vertex at last arrival."""
        self._before_action()
        edge = self.graph.edge(edge_id)
        if edge.is_blocked or not edge.can_leave(self.current_vertex):
            raise ValueError("Illegal departure")
        trip = Traversal.enter(edge, self.boost_remaining)
        cost = trip.fuel_used(trip.duration)
        if cost > self.fuel_ticks:
            raise ValueError("Insufficient fuel for this road")
        departure = self.elapsed
        if not self._advance_to(road_arrival(departure, trip.duration)):
            self.fuel_ticks -= trip.fuel_used(self.elapsed - departure)
            self._end("DNF", "time limit")
            return
        self._arrive(edge, cost)

    def _arrive(self, edge, cost):
        """Commit an arrival after the track events at this timestamp."""
        self.fuel_ticks -= cost
        self.current_vertex = edge.other(self.current_vertex)
        self._bought_here = False
        self._emit("arrive", edge=edge.id, fuel=self.fuel)
        if (self.nitro_charges < MAX_NITRO
                and self.graph.vertex(self.current_vertex).type == NITRO_PICKUP
                and self.events.collect_pickup(self.current_vertex)):
            self.nitro_charges += 1
            self._emit("pickup", charges=self.nitro_charges)
        if self.returning:
            self.returning = self.current_vertex != self.graph.start_id
            if self.returning:
                return
        self._credit_checkpoint()
        if (self.current_vertex == self.graph.finish_id
                and self.checkpoint_index == len(self.checkpoints)):
            self.lap_times.append(self.elapsed - self.lap_start)
            if len(self.lap_times) == self.laps:
                self._end("finished")
            else:
                self.returning = True
                self.checkpoint_index = 0
                self.lap_start = self.elapsed

    def _leg(self, nav, now):
        """Prefer the Navigator leg. Try a fuel-feasible detour to the same target."""
        if self.returning:
            leg = nav.shortestPath(self.current_vertex, nav.graph.start_id)
        else:
            leg = nav.planRoute(self).legs[0]
        if not leg.edges:
            return [], "no reachable route"
        if can_drive(nav.graph, self.current_vertex, leg.edges, self.fuel_ticks,
                     self._bought_here, now, self._boost_until):
            return leg.edges, "planned route"
        detour = fuel_detour(nav.graph, self.current_vertex, leg.dst, self.fuel_ticks,
                             self._bought_here)
        if detour and can_drive(nav.graph, self.current_vertex, detour, self.fuel_ticks,
                                self._bought_here, now, self._boost_until):
            return detour, "fuel detour"
        return [], "insufficient fuel"

    def _recovery_time(self):
        """Find the first scheduled state that allows progress from this vertex.

        Only a stranded car previews future batches. The copy isolates predictions
        from the live track, pickup stock, event IDs and heap counters.
        """
        boost_end = self._boost_until if self.boost_remaining else None
        if self.events.next_time is None:
            if boost_end is not None and self._leg(self.nav, boost_end)[0]:
                return boost_end
            return None
        future = deepcopy(self.events)
        while future.next_time is not None or boost_end is not None:
            at = min(t for t in (future.next_time, boost_end) if t is not None)
            for _ in future.batches_until(at):
                pass
            if boost_end == at:
                boost_end = None
            if self._leg(future.nav, at)[0]:
                return at
        return None

    def run(self):
        """Automatically drive ordered legs and take one pit stop per eligible visit."""
        previous_version = None
        while self.result is None:
            self._before_action()
            edges, reason = self._leg(self.nav, self.elapsed)
            if not edges:
                resume = self._recovery_time()
                if resume is None:
                    self._end("DNF", reason)
                else:
                    self._emit("wait", until=resume, reason=reason)
                    if not self._advance_to(resume):
                        self._end("DNF", "time limit")
                continue
            version = self.graph.version
            op = "reroute" if previous_version is not None and version != previous_version else "route"
            self._emit(op, edges=tuple(edges), reason=reason)
            previous_version = version
            for edge_id in edges:
                if available_purchase(self.graph, self.current_vertex, self.fuel_ticks,
                                      self._bought_here):
                    self.refuel()
                    if self.result is not None or self.graph.version != version:
                        break
                self.move(edge_id)
                if self.result is not None or self.graph.version != version:
                    break
        return self.result
