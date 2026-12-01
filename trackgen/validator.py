"""Circuit validator (Section 5.4): is a candidate track PLAYABLE?

A connected graph is not automatically playable.  validate() runs these checks
and reports every one (name, passed, detail), so a rejected candidate always
says WHY it was rejected.  Reachability work is delegated to Member 1's
Navigator (BFS, Dijkstra planRoute, dead-end analysis, bounded alternative
routes) - nothing is re-implemented here.

  format            loads with loadGraph(); one Start, one Finish;
                    checkpointOrder is exactly 1..k
  minimum-content   >= 10 checkpoints, >= 2 shortcuts, a cycle, a dead end,
                    >= 1 fuel station, >= 1 nitro pickup
  all-reachable     every vertex is reachable from Start (directed BFS)
  ordered-checkpoints  Start -> cp1 -> ... -> cpk -> Finish exists in the
                    DIRECTED graph (planRoute legs; one-way roads honoured)
  lap-return        Finish -> Start exists (a lap can be repeated)
  no-trap           no vertex is a directed trap (cannot ever reach Finish)
  two-routes        at least two distinct ordered start-finish lap routes:
                    some leg of the planned lap has an alternative route
  fuel-plan         at least one feasible fuel plan for `laps` laps with the
                    frozen fuel rules (tank 100, <= 40 units per stop at an
                    ACTIVE fuel station, consumption = effective edge fuel)
  racing-lines      (if the file has a "racing" object) its main route is a
                    simple lap Start -> checkpoints in order -> Finish -> Start
                    and its shortcuts are designated shortcut roads
  event-targets     (if the file has "events") every target exists and every
                    road_blockage still leaves the lap completable
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple

from graph import Navigator, loadGraph
from graph.graph import (CHECKPOINT, DEAD_END, FINISH, FUEL_STATION, Graph,
                         NITRO_PICKUP, START)

# Frozen fuel rules shared with the race engine (Member 2, race/resources.py).
TANK = 100.0
MAX_PURCHASE = 40.0
MIN_CHECKPOINTS = 10
MIN_SHORTCUTS = 2
EVENT_KINDS_EDGE = ("road_blockage", "shortcut", "oil_spill", "speed_restriction")
EVENT_KINDS_VERTEX = ("fuel_station", "nitro_booster")


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class ValidationReport:
    checks: List[Check] = field(default_factory=list)
    graph: Optional[Graph] = None
    fuel_route: List[int] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)

    @property
    def failed(self) -> List[Check]:
        return [c for c in self.checks if not c.passed]

    def add(self, name, passed, detail=""):
        self.checks.append(Check(name, bool(passed), detail))

    def summary(self) -> str:
        if self.ok:
            return f"VALID ({len(self.checks)} checks passed)"
        return "REJECTED: " + "; ".join(f"{c.name} ({c.detail})" for c in self.failed)

    def table(self) -> str:
        return "\n".join(f"  [{'ok' if c.passed else 'FAIL'}] {c.name:<20} {c.detail}"
                         for c in self.checks)


def simulate_fuel(graph: Graph, start: int, edges: Sequence[int],
                  tank: float = TANK, max_purchase: float = MAX_PURCHASE
                  ) -> Tuple[bool, float, Optional[int], int]:
    """Drive `edges` from `start`, filling up (max legal purchase) at EVERY
    active fuel station.  Filling to the maximum is optimal for FEASIBILITY:
    extra fuel never hurts, so if this fails no purchase plan succeeds.
    Returns (feasible, min fuel on arrival, edge where it ran dry, stops)."""
    fuel = tank
    lowest = fuel
    cur = start
    stops = 0
    for eid in edges:
        v = graph.vertex(cur)
        if v.type == FUEL_STATION and v.active and fuel < tank:
            fuel += min(max_purchase, tank - fuel)
            stops += 1
        e = graph.edge(eid)
        fuel -= e.effective_fuel
        if fuel < -1e-9:
            return False, fuel, eid, stops
        lowest = min(lowest, fuel)
        cur = e.other(cur)
    return True, lowest, None, stops


def _lap_route(nav: Navigator, preset: str) -> Optional[List[int]]:
    g = nav.graph
    lap = nav.planRouteFrom(g.start_id, 1, preset=preset)
    back = nav.shortestPath(g.finish_id, g.start_id, preset=preset)
    if not lap.found or not back.found:
        return None
    return list(lap.edges) + list(back.edges)


def check_racing_lines(graph: Graph, racing: dict) -> Tuple[bool, str]:
    main = racing.get("main") or []
    order = []
    v = graph.start_id
    for eid in main:
        if eid not in graph.edges:
            return False, f"main edge {eid} does not exist"
        e = graph.edges[eid]
        if v in order or not e.can_leave(v):
            return False, f"main route is not a simple directed lap at edge {eid}"
        order.append(v)
        v = e.other(v)
    if v != graph.start_id:
        return False, "main route does not return to Start"
    if graph.finish_id not in order:
        return False, "main route misses Finish"
    req = [c.id for c in graph.checkpoints()]
    seen = [x for x in order[:order.index(graph.finish_id)] if x in req]
    if seen != req:
        return False, "main route does not visit checkpoints in order before Finish"
    for eid in racing.get("shortcuts", []):
        e = graph.edges.get(eid)
        if e is None or not e.is_shortcut or e.frm not in order or e.to not in order:
            return False, f"shortcut {eid} is not a designated shortcut on the lap"
        i, j = order.index(e.frm), order.index(e.to)
        if i >= j or any(x in req or x == graph.finish_id for x in order[i + 1:j]):
            return False, f"shortcut {eid} skips a checkpoint"
    return True, f"main lap of {len(main)} roads, {len(racing.get('shortcuts', []))} shortcuts"


def validate(source: Any, laps: int = 2) -> ValidationReport:
    rep = ValidationReport()
    data = None
    if isinstance(source, dict):
        data = source
    elif isinstance(source, str) and not source.lstrip().startswith("{"):
        import json
        try:
            with open(source, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            rep.add("format", False, f"cannot read file: {exc}")
            return rep
    try:
        g = loadGraph(copy.deepcopy(data) if data is not None else source)
    except (ValueError, KeyError, TypeError) as exc:
        rep.add("format", False, str(exc))
        return rep
    rep.graph = g
    starts = g.vertices_of_type(START)
    finishes = g.vertices_of_type(FINISH)
    orders = sorted(v.checkpoint_order for v in g.checkpoints())
    fmt_ok = len(starts) == 1 and len(finishes) == 1 and orders == list(range(1, len(orders) + 1))
    rep.add("format", fmt_ok, f"{len(g.vertices)} vertices, {len(g.edges)} roads, "
            f"{len(starts)} start, {len(finishes)} finish, checkpoint orders 1..{len(orders)}"
            if fmt_ok else f"starts={len(starts)} finishes={len(finishes)} orders={orders}")
    if not fmt_ok:
        return rep
    nav = Navigator(g)

    n_short = sum(1 for e in g.edges.values() if e.is_shortcut)
    n_fuel = len(g.vertices_of_type(FUEL_STATION))
    n_nitro = len(g.vertices_of_type(NITRO_PICKUP))
    dead = nav.deadEnds()
    cyc = nav.hasCycle()
    missing = []
    if len(orders) < MIN_CHECKPOINTS:
        missing.append(f"only {len(orders)} checkpoints")
    if n_short < MIN_SHORTCUTS:
        missing.append(f"only {n_short} shortcuts")
    if not cyc:
        missing.append("no cycle")
    if not dead:
        missing.append("no dead end")
    if n_fuel < 1:
        missing.append("no fuel station")
    if n_nitro < 1:
        missing.append("no nitro pickup")
    rep.add("minimum-content", not missing, "; ".join(missing) if missing else
            f"{len(orders)} checkpoints, {n_short} shortcuts, cycle, {len(dead)} dead-end "
            f"vertices, {n_fuel} fuel stations, {n_nitro} nitro pickups")

    reach = nav.bfs(g.start_id)
    unreached = sorted(set(g.vertices) - reach.reachable)
    rep.add("all-reachable", not unreached,
            "every vertex reachable from Start" if not unreached else f"unreachable: {unreached}")

    plan = nav.planRouteFrom(g.start_id, 1)
    rep.add("ordered-checkpoints", plan.found,
            f"lap plan of {len(plan.edges)} roads, {len(plan.legs)} legs" if plan.found
            else f"leg {plan.failed_leg} unreachable in the directed graph")

    back = nav.shortestPath(g.finish_id, g.start_id)
    rep.add("lap-return", back.found, f"Finish -> Start in {len(back.edges)} roads"
            if back.found else "no directed road from Finish back to Start")

    traps = sorted(v for v, why in dead.items() if why == "cannot-reach-finish")
    rep.add("no-trap", not traps, "no directed traps" if not traps
            else f"vertices that can never reach Finish: {traps}")

    if plan.found:
        legs_with_alt = 0
        for leg in plan.legs:
            alts = nav.alternativeRoutes(leg.src, leg.dst, leg.edges, max_routes=1,
                                         max_expansions=20_000)
            if alts.routes:
                legs_with_alt += 1
        rep.add("two-routes", legs_with_alt >= 1,
                f"{legs_with_alt} of {len(plan.legs)} legs have an alternative route "
                f"(>= 2 distinct ordered lap routes)" if legs_with_alt else
                "the planned lap is the only ordered route")
    else:
        rep.add("two-routes", False, "no ordered lap route at all")

    routes = []
    if data and isinstance(data.get("racing"), dict) and data["racing"].get("main"):
        routes.append(("racing main line", list(data["racing"]["main"])))
    for preset in ("Economy", "Balanced"):
        r = _lap_route(nav, preset)
        if r:
            routes.append((f"{preset} lap plan", r))
    fuel_ok, fuel_detail = False, "no lap route to test"
    for label, lap in routes:
        ok, low, dry, stops = simulate_fuel(g, g.start_id, lap * laps)
        if ok:
            fuel_ok = True
            fuel_detail = (f"{laps} laps on the {label}: {stops} stops, lowest fuel "
                           f"{low:.1f}/{TANK:.0f}")
            rep.fuel_route = lap
            break
        fuel_detail = f"{label}: runs dry on road {dry} ({laps} laps)"
    rep.add("fuel-plan", fuel_ok, fuel_detail)

    if data and isinstance(data.get("racing"), dict):
        ok, detail = check_racing_lines(g, data["racing"])
        rep.add("racing-lines", ok, detail)

    if data and data.get("events"):
        problems = []
        for ev in data["events"]:
            kind, target = ev.get("kind"), ev.get("target")
            if kind in EVENT_KINDS_EDGE and target not in g.edges:
                problems.append(f"{kind}: no edge {target}")
            elif kind in EVENT_KINDS_VERTEX and target not in g.vertices:
                problems.append(f"{kind}: no vertex {target}")
            elif kind not in EVENT_KINDS_EDGE + EVENT_KINDS_VERTEX:
                problems.append(f"unknown event kind {kind}")
            elif kind == "shortcut" and not g.edges[target].is_shortcut:
                problems.append(f"shortcut event on non-shortcut road {target}")
            elif kind == "road_blockage":
                g.block_edge(target)
                ok = nav.planRouteFrom(g.start_id, 1).found and \
                    nav.shortestPath(g.finish_id, g.start_id).found
                g.unblock_edge(target)
                if not ok:
                    problems.append(f"blocking road {target} makes the lap impossible")
        rep.add("event-targets", not problems, "; ".join(problems) if problems
                else f"{len(data['events'])} events, all targets valid, closures survivable")
    return rep
