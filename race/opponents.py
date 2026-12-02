"""Circuit-authored driving choices and resource advice on the current graph."""
from dataclasses import dataclass
from math import ceil
from race.planner import FuelPlan, Pickup, refuel_plan, select_pickups
from race.resources import MAX_NITRO


class RacingLines:
    def __init__(self, graph, data):
        self.main = {}
        order = []
        vertex = graph.start_id
        for edge_id in data["main"]:
            edge = graph.edge(edge_id)
            if vertex in self.main or not edge.can_leave(vertex):
                raise ValueError("Main route must form a directed, simple lap including its return")
            self.main[vertex] = edge_id
            order.append(vertex)
            vertex = edge.other(vertex)
        required = [v.id for v in graph.checkpoints()]
        if (vertex != graph.start_id or graph.finish_id not in order
                or [v for v in order[:order.index(graph.finish_id)] if v in required] != required):
            raise ValueError("Main route must visit ordered checkpoints, Finish and Start")
        self.shortcuts = {}
        for eid in data["shortcuts"]:
            edge = graph.edge(eid)
            if not edge.is_shortcut or edge.frm not in order or edge.to not in order:
                raise ValueError("Invalid designated shortcut")
            i, j = order.index(edge.frm), order.index(edge.to)
            if i >= j or any(v in required or v == graph.finish_id for v in order[i+1:j]):
                raise ValueError("Shortcut skips a lap objective")
            self.shortcuts.setdefault(edge.frm, []).append(eid)
        self.detours = {}
        self.continuation = {}
        self.pickups = {}
        for key in ("detours", "pickups"):
            for entry in data.get(key, []):
                eid = entry["edge"]
                start = next((v for v in order if self.main[v] == eid), None)
                if start is None or not entry["path"]:
                    raise ValueError("Branch must replace a main road")
                path = entry["path"]
                vertex = start
                interior = []
                for branch_id in path:
                    edge = graph.edge(branch_id)
                    if not edge.can_leave(vertex):
                        raise ValueError("Disconnected branch")
                    if vertex != start:
                        if vertex in order or vertex in self.continuation:
                            raise ValueError("Branch interiors must be distinct")
                        interior.append(vertex)
                        self.continuation[vertex] = branch_id
                    vertex = edge.other(vertex)
                if vertex != graph.edge(eid).other(start):
                    raise ValueError("Branch must rejoin at the replaced road's endpoint")
                if key == "detours":
                    self.detours[eid] = path
                else:
                    pickup = entry["vertex"]
                    if pickup not in interior or graph.vertex(pickup).type != "NitroPickup":
                        raise ValueError("Pickup branch must pass the specified pickup")
                    self.pickups[eid] = entry

    def authored_edge(self, graph, vertex, strategy):
        if vertex in self.continuation:
            eid = self.continuation[vertex]
            return None if graph.edge(eid).is_blocked else eid
        if strategy == "shortcut":
            for eid in self.shortcuts.get(vertex, []):
                if not graph.edge(eid).is_blocked:
                    return eid
        eid = self.main.get(vertex)
        if eid is None:
            return None
        if not graph.edge(eid).is_blocked:
            return eid
        detour = self.detours.get(eid, [])
        if detour and all(not graph.edge(e).is_blocked for e in detour):
            return detour[0]
        return None


@dataclass(frozen=True)
class Advice:
    edges: tuple
    pickups: tuple
    cost: int
    benefit: int
    fuel_plan: FuelPlan | None
    first_detour_cost: int


def advise(car, nav, lines, edges, budget, method, fuel_tail=()):
    """One snapshot. Budget is extra driving seconds, benefit is pickup utility."""
    graph = nav.graph
    vertex = car.current_vertex
    options = {}
    baseline_stock = set()
    for index, eid in enumerate(edges):
        edge = graph.edge(eid)
        branch = lines.pickups.get(eid)
        if branch and lines.main.get(vertex) == eid and eid not in options:
            pickup = graph.vertex(branch["vertex"])
            roads = [graph.edge(e) for e in branch["path"]]
            if pickup.active and all(not e.is_blocked for e in roads):
                seconds = ceil(max(0, sum(e.effective_time for e in roads) - edge.effective_time))
                options[eid] = (index, Pickup(pickup.id, seconds, branch["benefit"]), branch["path"])
        vertex = edge.other(vertex)
        if graph.vertex(vertex).type == "NitroPickup" and graph.vertex(vertex).active:
            baseline_stock.add(vertex)
    options = [option for option in options.values() if option[1].id not in baseline_stock]
    slots = max(0, MAX_NITRO - car.nitro_charges - len(baseline_stock))
    choice = select_pickups([item for _, item, _ in options], budget, method, slots)
    replacements = {i: (item, path) for i, item, path in options if item.id in choice.items}
    route = []
    for i, eid in enumerate(edges):
        route.extend(replacements[i][1] if i in replacements else [eid])
    fuel = refuel_plan(graph, car.current_vertex, [*route, *fuel_tail], car.fuel_ticks, car._bought_here)
    if fuel is None and replacements:
        fuel = refuel_plan(graph, car.current_vertex, [*edges, *fuel_tail], car.fuel_ticks, car._bought_here)
        return Advice(tuple(edges), (), 0, 0, fuel, 0)
    return Advice(tuple(route), choice.items, choice.cost, choice.benefit, fuel,
                  replacements[0][0].cost if 0 in replacements else 0)
