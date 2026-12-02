"""Resource planners shared by driving decisions and Algorithm Lab step generators."""
from dataclasses import dataclass
from fractions import Fraction
from common.steps import run_to_completion
from graph import FUEL_STATION
from race.resources import TANK, MAX_PURCHASE, STOP_SECONDS, fuel_ticks


@dataclass(frozen=True)
class Pickup:
    id: int
    cost: int
    benefit: int


@dataclass(frozen=True)
class Selection:
    items: tuple
    cost: int
    benefit: int
    states: int


def pickup_steps(items, budget, method="dp", emit=True, slots=None):
    """Integer detour seconds. An optional inventory bound limits selected items."""
    items = sorted(items, key=lambda item: item.id)
    if type(budget) is not int or budget < 0 or (slots is not None and
            (type(slots) is not int or slots < 0)):
        raise ValueError("Invalid budget or inventory capacity")
    if len({i.id for i in items}) != len(items) or any(
            type(x) is not int or x < 0 for i in items for x in (i.cost, i.benefit)):
        raise ValueError("Pickups need distinct IDs and nonnegative integer costs and benefits")
    selected = []
    states = 0
    if method == "greedy":
        order = sorted(items, key=lambda i: (i.cost != 0, -Fraction(i.benefit, i.cost or 1)
                                              if i.cost else 0, i.id))
        left = budget
        for i in order:
            take = i.benefit > 0 and i.cost <= left and (slots is None or len(selected) < slots)
            if take:
                selected.append(i)
                left -= i.cost
            states += 1
            if emit:
                yield dict(op="consider", item=i.id, take=take, remaining=left)
    elif method == "dp":
        # With unlimited inventory, one plane suffices for each item/budget row.
        limited = slots is not None and slots < len(items)
        k = slots if limited else 0
        table = [[[0] * (budget + 1) for _ in range(k + 1)]]
        for i in items:
            prev = table[-1]
            row = [line.copy() for line in prev]
            for s in range(k + 1):
                for b in range(budget + 1):
                    if i.cost <= b and (not limited or s > 0):
                        row[s][b] = max(prev[s][b], i.benefit + prev[s-int(limited)][b-i.cost])
                    states += 1
                    if emit:
                        yield dict(op="cell", item=i.id, budget=b, slots=s, benefit=row[s][b])
            table.append(row)
        b, s = budget, k
        for n in range(len(items), 0, -1):
            if table[n][s][b] != table[n-1][s][b]:
                i = items[n-1]
                selected.append(i)
                b -= i.cost
                s -= int(limited)
        selected.reverse()
    else:
        raise ValueError("Choose dp or greedy")
    return Selection(tuple(i.id for i in selected), sum(i.cost for i in selected),
                     sum(i.benefit for i in selected), states)


def select_pickups(items, budget, method="dp", slots=None):
    return run_to_completion(pickup_steps(items, budget, method, False, slots))


@dataclass(frozen=True)
class FuelPlan:
    purchases: tuple  # tenths, indexed by edge departure
    stop_time: float
    final_fuel: int
    states: int


def refuel_steps(graph, vertex, edges, fuel, bought_here=False, emit=True):
    """Fixed unboosted route. DP labels map arrival fuel to minimum paid stops."""
    if type(fuel) is not int or not 0 <= fuel <= TANK:
        raise ValueError("Starting fuel must be in tank tenths")
    labels = {fuel: 0}
    parents = []
    states = 0
    for index, eid in enumerate(edges):
        edge = graph.edge(eid)
        if edge.is_blocked or not edge.can_leave(vertex):
            return None
        station = graph.vertex(vertex)
        can_buy = station.type == FUEL_STATION and station.active and not (index == 0 and bought_here)
        need = fuel_ticks(edge.effective_fuel)
        following, parent = {}, {}
        for f, stops in labels.items():
            # Every positive amount costs the same. A maximal fill dominates
            # smaller positive purchases at this stop for all later edges.
            maximum = min(TANK-f, MAX_PURCHASE) if can_buy else 0
            for a in ((0, maximum) if maximum else (0,)):
                after = f + a - need
                count = stops + int(a > 0)
                states += 1
                if after >= 0 and count < following.get(after, float("inf")):
                    following[after] = count
                    parent[after] = (f, a)
                if emit:
                    yield dict(op="transition", edge=eid, fuel=f, purchase=a, remaining=after)
        if not following:
            return None
        parents.append(parent)
        labels = following
        vertex = edge.other(vertex)
    final = min(labels, key=lambda f: (labels[f], -f))
    cursor = final
    purchases = []
    for parent in reversed(parents):
        cursor, amount = parent[cursor]
        purchases.append(amount)
    return FuelPlan(tuple(reversed(purchases)), labels[final]*STOP_SECONDS, final, states)


def refuel_plan(graph, vertex, edges, fuel, bought_here=False):
    return run_to_completion(refuel_steps(graph, vertex, edges, fuel, bought_here, False))
