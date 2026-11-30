"""Shared race physics. Fuel is stored in tenths, rounded up once per road."""
from collections import deque
from dataclasses import dataclass
from math import ceil, isfinite, ulp

from graph import FUEL_STATION, Edge, Graph
from race.clock import road_arrival, timestamp


FUEL_SCALE = 10
TANK = 100 * FUEL_SCALE
MAX_PURCHASE = 40 * FUEL_SCALE
STOP_SECONDS = 5.0
INITIAL_NITRO = 1
MAX_NITRO = 3
BOOST_SECONDS = 4.0
BOOST_SPEED = 1.5
BOOST_FUEL = 2.0


def fuel_ticks(units):
    scaled = units * FUEL_SCALE
    nearest = round(scaled)
    # An exact decimal tenth can be a few floating-point steps above an integer.
    if abs(scaled - nearest) <= 4 * ulp(scaled):
        return nearest
    return ceil(scaled)


def purchase_ticks(units):
    if isinstance(units, bool) or not isinstance(units, (int, float)):
        raise ValueError("Purchase must be a number of fuel units")
    if not isfinite(units) or not 0 <= units <= MAX_PURCHASE / FUEL_SCALE:
        raise ValueError("Purchase must be between 0 and 40 units")
    ticks = round(units * FUEL_SCALE)
    if abs(units * FUEL_SCALE - ticks) > 4 * ulp(units * FUEL_SCALE):
        raise ValueError("Purchase fuel in tenths of a unit")
    return ticks


def available_purchase(graph, vertex, fuel, bought_here):
    station = graph.vertex(vertex)
    if bought_here or station.type != FUEL_STATION or not station.active:
        return 0
    return min(MAX_PURCHASE, TANK - fuel)


@dataclass(frozen=True)
class Traversal:
    """Entry conditions for one edge, including the part covered under nitro."""
    normal_time: float
    normal_fuel: float
    boost_speed: float
    boosted_seconds: float
    duration: float

    @classmethod
    def enter(cls, edge: Edge, boost_remaining: float):
        # A speed cap already sets the maximum speed on this road.
        speed = 1.0 if edge.time_factor > 1 else BOOST_SPEED
        normal_time = edge.effective_time
        boosted = min(boost_remaining, normal_time / speed)
        duration = boosted + max(0.0, normal_time - boosted * speed)
        return cls(normal_time, edge.effective_fuel, speed, boosted, duration)

    def fuel_used(self, seconds):
        if self.normal_time == 0:
            return fuel_ticks(self.normal_fuel)
        seconds = min(seconds, self.duration)
        boosted = min(seconds, self.boosted_seconds)
        normal = seconds - boosted
        fraction = (boosted * self.boost_speed * BOOST_FUEL + normal) / self.normal_time
        return fuel_ticks(self.normal_fuel * fraction)


def can_drive(graph, vertex, edges, fuel, bought_here, now, boost_until):
    """Replay a proposed leg under the current conditions and automatic pit stops."""
    for edge_id in edges:
        purchase = available_purchase(graph, vertex, fuel, bought_here)
        if purchase:
            fuel += purchase
            now = timestamp(now + STOP_SECONDS)
        edge = graph.edge(edge_id)
        trip = Traversal.enter(edge, max(0.0, boost_until - now))
        fuel -= trip.fuel_used(trip.duration)
        if fuel < 0:
            return False
        now = road_arrival(now, trip.duration)
        vertex = edge.other(vertex)
        bought_here = False
    return True


def fuel_detour(graph: Graph, start, target, fuel, bought_here):
    """Find a feasible unboosted leg, including stops, if the preferred leg is too costly.

    A visit with more fuel after refuelling dominates one with less at the same
    vertex. Integer fuel bounds improvements even when station loops are useful.
    The parent keys preserve the chosen road when parallel roads exist.
    """
    fuel += available_purchase(graph, start, fuel, bought_here)
    initial = (start, fuel)
    queue = deque([initial])
    best = {start: fuel}
    parent = {}
    while queue:
        state = queue.popleft()
        vertex, remaining = state
        if vertex == target:
            edges = []
            while state != initial:
                state, edge_id = parent[state]
                edges.append(edge_id)
            return edges[::-1]
        for edge, neighbor in graph.neighbors(vertex):
            after = remaining - fuel_ticks(edge.effective_fuel)
            if after < 0:
                continue
            after += available_purchase(graph, neighbor, after, False)
            if after > best.get(neighbor, -1):
                best[neighbor] = after
                next_state = (neighbor, after)
                parent[next_state] = (state, edge.id)
                queue.append(next_state)
    return []
