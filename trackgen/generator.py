"""Automatic circuit generation (Section 5.4 pipeline, Advanced Challenge 1).

Pipeline for one ATTEMPT (all randomness comes from one seeded RNG, so a
(spec, seed) pair always produces the same circuit):

  1  place vertices        ring points around a closed curve (oval / peanut /
                           teardrop) + satellite points off the ring, with a
                           minimum spacing
  2  candidate roads       k-nearest-neighbour pairs, kept only if they do not
                           cross a shorter candidate (planar road network)
  3  connectivity check    union-find; a disconnected candidate graph would only
                           give a spanning FOREST, so the attempt is rejected
  4  MST backbone          Kruskal (trackgen/mst.py), weight = road length
  5  lap loop              the LONGEST fundamental cycle of the MST: add the
                           non-tree candidate road whose tree path is longest
  6  extra roads           2 shortcut chords across the lap (one-way, shorter
                           but harder) + extra candidate roads that create
                           alternative routes (cycles)
  7  stage A backtracking  Start / checkpoints 1..10 / Finish / fuel stations
                           on the lap (pruning rules below)
  8  stage B backtracking  nitro-pickup branches, a one-way detour branch, a
                           dead-end tip and obstacles off/along the lap
  9  attributes + one-way  distance >= straight line (keeps A* admissible),
                           time, fuel, difficulty; branch roads one-way
 10  validate              trackgen/validator.py (uses Member 1's Navigator)

Any failed stage rejects the attempt with a reason; the generator retries with
the next attempt seed, up to MAX_ATTEMPTS (documented retry limit).

Pruning rules (what each prunes and why it is safe):
  capacity          a checkpoint position that leaves too few lap positions for
                    the remaining checkpoints + Finish: no completion exists
  order             positions must increase along the lap (checkpoint order)
  shortcut-interior required vertices / stations may not sit inside a
                    shortcut's span, otherwise the shortcut would skip them
  checkpoint-spacing consecutive checkpoints at least MIN_CP_SPACING apart
  max-degree        checkpoints only on vertices of degree <= MAX_DEGREE; new
                    roads never raise a vertex above MAX_DEGREE
  station-spacing   fuel stations >= 3 lap roads apart AND the lap fuel between
                    consecutive stations <= MAX_STATION_GAP_FUEL (guarantees a
                    feasible fuel plan, the validator still checks it)
  branch-distinct   a satellite / main road is used by at most one branch
  pickup-spacing    nitro branches >= 4 lap roads apart
  crossing          a new road may not cross an existing road
  bridge            no obstacle on a bridge road (a closure there would cut the
                    track in two) - bridges found with Tarjan's DFS
  obstacle-spacing  obstacle roads >= 3 hops apart
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from common.steps import run_to_completion
from trackgen.backtracking import solve_steps
from trackgen.geometry import bridges, crosses, dist, hop_distances
from trackgen.mst import UnionFind, kruskal_steps
from trackgen.validator import validate

MAX_ATTEMPTS = 25
MAX_DEGREE = 4
N_CHECKPOINTS = 10
MIN_LAP = 20
MIN_CP_SPACING = 45.0
MAX_STATION_GAP_FUEL = 22.0
FUEL_PER_DISTANCE = 0.035
NODE_LIMIT = 60_000


@dataclass
class CircuitSpec:
    name: str
    seed: int
    shape: str = "oval"            # oval | peanut | teardrop
    n_ring: int = 26
    n_satellites: int = 11
    rx: float = 320.0
    ry: float = 200.0
    k_neighbors: int = 4
    n_stations: int = 4
    n_pickups: int = 2
    n_obstacles: int = 3
    n_extra: int = 2


@dataclass
class Attempt:
    attempt: int
    seed: int
    ok: bool
    stage: str
    reason: str
    stats: dict = field(default_factory=dict)


@dataclass
class GenerationResult:
    spec: CircuitSpec
    data: Optional[dict]
    attempts: List[Attempt]
    report: object = None

    @property
    def ok(self) -> bool:
        return self.data is not None

    @property
    def rejected(self) -> List[Attempt]:
        return [a for a in self.attempts if not a.ok]


class Reject(Exception):
    def __init__(self, stage, reason, stats=None):
        super().__init__(reason)
        self.stage, self.reason, self.stats = stage, reason, stats or {}


# ---------------------------------------------------------------------------
# 1-2  points and candidate roads
# ---------------------------------------------------------------------------
def _shape_radius(shape: str, t: float) -> float:
    if shape == "oval":
        return 1.0
    if shape == "peanut":
        return 1.0 + 0.38 * math.cos(2 * t)            # pinched waist (concave)
    if shape == "teardrop":
        return 0.82 + 0.28 * math.cos(t)
    raise ValueError(f"unknown shape {shape!r}")


def place_points(spec: CircuitSpec, rng: random.Random) -> Dict[int, Tuple[float, float]]:
    pts: Dict[int, Tuple[float, float]] = {}
    for i in range(spec.n_ring):
        t = 2 * math.pi * (i + rng.uniform(-0.18, 0.18)) / spec.n_ring
        r = _shape_radius(spec.shape, t) * rng.uniform(0.95, 1.05)
        pts[i] = (round(spec.rx * r * math.cos(t), 1), round(spec.ry * r * math.sin(t), 1))
    nid = spec.n_ring
    tries = 0
    while nid < spec.n_ring + spec.n_satellites and tries < 2000:
        tries += 1
        t = rng.uniform(0, 2 * math.pi)
        side = rng.choice((1.0, 1.0, -1.0))           # mostly outside the ring
        r = _shape_radius(spec.shape, t) * (1 + side * rng.uniform(0.18, 0.32))
        p = (round(spec.rx * r * math.cos(t), 1), round(spec.ry * r * math.sin(t), 1))
        if all(dist(p, q) >= 42.0 for q in pts.values()):
            pts[nid] = p
            nid += 1
    return pts


def candidate_roads(pts: Dict[int, Tuple[float, float]], k: int) -> List[Tuple[int, int, float]]:
    pairs = set()
    ids = list(pts)
    for u in ids:
        near = sorted((dist(pts[u], pts[v]), v) for v in ids if v != u)[:k]
        for _, v in near:
            pairs.add((min(u, v), max(u, v)))
    ordered = sorted(pairs, key=lambda p: (dist(pts[p[0]], pts[p[1]]), p))
    kept: List[Tuple[int, int, float]] = []
    for u, v in ordered:
        if any(crosses(pts[u], pts[v], pts[a], pts[b]) for a, b, _ in kept):
            continue
        kept.append((u, v, round(dist(pts[u], pts[v]), 2)))
    return kept


# ---------------------------------------------------------------------------
# 5  lap loop = longest fundamental cycle of the MST
# ---------------------------------------------------------------------------
def longest_fundamental_cycle(vertices, tree_edges, non_tree) -> Tuple[List[int], Optional[tuple]]:
    adj = {v: [] for v in vertices}
    for u, v, *_ in tree_edges:
        adj[u].append(v)
        adj[v].append(u)
    best, best_edge, best_len = [], None, -1.0
    for c in non_tree:
        u, v = c[0], c[1]
        parent = {u: None}                      # tree path u -> v (BFS in tree)
        q = [u]
        for x in q:
            if x == v:
                break
            for y in adj[x]:
                if y not in parent:
                    parent[y] = x
                    q.append(y)
        if v not in parent:
            continue
        path = []
        x = v
        while x is not None:
            path.append(x)
            x = parent[x]
        path.reverse()                          # u ... v ; closing road v -> u
        if len(path) > len(best) or (len(path) == len(best) and c[2] > best_len):
            best, best_edge, best_len = path, c, c[2]
    return best, best_edge


# ---------------------------------------------------------------------------
# the generator
# ---------------------------------------------------------------------------
class _Builder:
    """Mutable state of one attempt (roads as undirected pairs + metadata)."""

    def __init__(self, pts):
        self.pts = pts
        self.roads: Dict[Tuple[int, int], dict] = {}

    def key(self, u, v):
        return (min(u, v), max(u, v))

    def has(self, u, v):
        return self.key(u, v) in self.roads

    def degree(self, v):
        return sum(1 for a, b in self.roads if v in (a, b))

    def crosses_any(self, u, v):
        p, q = self.pts[u], self.pts[v]
        return any(crosses(p, q, self.pts[a], self.pts[b]) for a, b in self.roads)

    def add(self, u, v, kind, **meta):
        self.roads[self.key(u, v)] = {"u": u, "v": v, "kind": kind, **meta}

    def neighbors(self, v):
        return [b if a == v else a for a, b in self.roads if v in (a, b)]


def generate_steps(spec: CircuitSpec, emit: bool = True, max_attempts: int = MAX_ATTEMPTS):
    attempts: List[Attempt] = []
    for attempt in range(max_attempts):
        seed = spec.seed * 1000 + attempt
        if emit:
            yield {"op": "attempt", "attempt": attempt, "seed": seed}
        try:
            data, stats = yield from _attempt_steps(spec, random.Random(seed), emit)
            data["generator"] = {"seed": spec.seed, "attempt": attempt, "shape": spec.shape,
                                 **stats}
            report = validate(data)
            if not report.ok:
                raise Reject("validate", report.summary(), stats)
            attempts.append(Attempt(attempt, seed, True, "done", "valid", stats))
            if emit:
                yield {"op": "valid", "attempt": attempt}
            return GenerationResult(spec, data, attempts, report)
        except Reject as rj:
            attempts.append(Attempt(attempt, seed, False, rj.stage, rj.reason, rj.stats))
            if emit:
                yield {"op": "rejected", "attempt": attempt, "stage": rj.stage,
                       "reason": rj.reason}
    return GenerationResult(spec, None, attempts, None)


def generate(spec: CircuitSpec, max_attempts: int = MAX_ATTEMPTS) -> GenerationResult:
    return run_to_completion(generate_steps(spec, emit=False, max_attempts=max_attempts))


def _attempt_steps(spec: CircuitSpec, rng: random.Random, emit: bool):
    stats: dict = {}
    # 1-2 ------------------------------------------------------------------
    pts = place_points(spec, rng)
    if emit:
        yield {"op": "points", "points": dict(pts)}
    cands = candidate_roads(pts, spec.k_neighbors)
    if emit:
        yield {"op": "candidates", "edges": [(u, v) for u, v, _ in cands]}
    # 3 ----------------------------------------------------------------------
    uf = UnionFind(pts)
    for u, v, _ in cands:
        uf.union(u, v)
    stats["candidates"] = len(cands)
    if uf.sets > 1:
        raise Reject("connectivity", f"candidate graph has {uf.sets} components: Kruskal "
                     f"would build a spanning forest, not one tree", stats)
    # 4 ----------------------------------------------------------------------
    mst = yield from kruskal_steps(list(pts), cands, emit)
    stats["mstWeight"] = round(mst.total_weight, 1)
    tree = {(min(u, v), max(u, v)) for u, v, _ in mst.edges}
    non_tree = [c for c in cands if (c[0], c[1]) not in tree]
    # 5 ----------------------------------------------------------------------
    lap, closing = longest_fundamental_cycle(list(pts), mst.edges, non_tree)
    if len(lap) < MIN_LAP:
        raise Reject("lap", f"longest fundamental cycle has only {len(lap)} vertices "
                     f"(need {MIN_LAP})", stats)
    # orientation and start rotation
    if rng.random() < 0.5:
        lap.reverse()
    r0 = rng.randrange(len(lap))
    lap = lap[r0:] + lap[:r0]
    L = len(lap)
    pos = {v: i for i, v in enumerate(lap)}
    stats["lapVertices"] = L
    if emit:
        yield {"op": "lap", "vertices": list(lap)}
    b = _Builder(pts)
    for u, v, _ in mst.edges:
        b.add(u, v, "tree")
    b.add(closing[0], closing[1], "closing")
    # 6 shortcuts ----------------------------------------------------------
    chords = []
    for i in range(1, L - 1):
        for gap in (2, 3, 4, 5):
            j = i + gap
            if j > L - 2:
                break
            u, v = lap[i], lap[j]
            if b.has(u, v) or b.degree(u) >= MAX_DEGREE or b.degree(v) >= MAX_DEGREE:
                continue
            along = sum(dist(pts[lap[x]], pts[lap[x + 1]]) for x in range(i, j))
            straight = dist(pts[u], pts[v])
            if straight > 0.85 * along or b.crosses_any(u, v):
                continue
            chords.append((along - straight, i, j))
    chords.sort(key=lambda c: (-c[0], c[1], c[2]))
    shortcuts: List[Tuple[int, int]] = []
    for saving, i, j in chords:
        if any(not (j < a or i > c) for a, c in shortcuts):      # spans overlap
            continue
        u, v = lap[i], lap[j]
        if b.degree(u) >= MAX_DEGREE or b.degree(v) >= MAX_DEGREE or b.crosses_any(u, v):
            continue
        shortcuts.append((i, j))
        b.add(u, v, "shortcut", frm=u, to=v)
        if emit:
            yield {"op": "shortcut", "u": u, "v": v}
        if len(shortcuts) == 2:
            break
    if len(shortcuts) < 2:
        raise Reject("shortcuts", f"only {len(shortcuts)} valid shortcut chords", stats)
    reserved = {p for i, j in shortcuts for p in range(i + 1, j)}
    # extra roads for alternative routes (cycles) ---------------------------
    extra = 0
    for u, v, w in sorted(non_tree, key=lambda c: (c[2], c[0], c[1])):
        if extra >= spec.n_extra:
            break
        if b.has(u, v) or b.degree(u) < 2 or b.degree(v) < 2:
            continue
        if b.degree(u) >= MAX_DEGREE or b.degree(v) >= MAX_DEGREE or b.crosses_any(u, v):
            continue
        if u in pos and v in pos and min(abs(pos[u] - pos[v]), L - abs(pos[u] - pos[v])) < 3:
            continue
        b.add(u, v, "extra")
        extra += 1
        if emit:
            yield {"op": "extra", "u": u, "v": v}
    stats["extraRoads"] = extra
    # attributes for every road that exists now (needed for fuel gaps) -------
    attrs: Dict[Tuple[int, int], dict] = {}

    def attribute(key, kind):
        u, v = key
        straight = dist(pts[u], pts[v])
        if kind == "shortcut":
            d = straight * 1.02
            diff = rng.choice((4, 5))
            fuel_rate = FUEL_PER_DISTANCE * 1.25
        else:
            d = straight * rng.uniform(1.03, 1.2)
            diff = rng.choice((1, 1, 2, 2, 3)) if kind in ("tree", "closing") else rng.randint(2, 4)
            fuel_rate = FUEL_PER_DISTANCE
        attrs[key] = {"distance": round(d, 1),
                      "baseTime": round(d * (0.05 + 0.012 * diff), 2),
                      "fuelCost": round(d * fuel_rate, 2), "difficulty": diff}

    for key, r in b.roads.items():
        attribute(key, r["kind"])

    def lap_fuel(i, j):                     # fuel along the lap from position i to j (cyclic)
        total, x = 0.0, i
        while x != j:
            y = (x + 1) % L
            a = attrs[b.key(lap[x], lap[y])]
            total += a["fuelCost"] * (1 + 0.1 * (a["difficulty"] - 1))
            x = y
        return total

    # 7 stage A: fuel stations, then checkpoints 1..10 and Finish ----------
    # Stations are assigned FIRST: their constraint (fuel gaps all round the
    # lap) does not depend on the checkpoints, so ordering them first avoids
    # thrashing (re-trying every checkpoint layout for a bad station layout).
    cp_vars = [f"cp{k}" for k in range(1, N_CHECKPOINTS + 1)]
    # enough stations that MAX_STATION_GAP_FUEL can be met all round the lap
    n_st = max(spec.n_stations, math.ceil(lap_fuel(0, L - 1) /
                                          (0.8 * MAX_STATION_GAP_FUEL)))
    stats["stations"] = n_st
    st_vars = [f"station{k}" for k in range(1, n_st + 1)]
    variables = st_vars + cp_vars + ["finish"]
    station_order = list(range(1, L))
    rng.shuffle(station_order)

    def stations_of(asg):
        return [asg[s] for s in st_vars if s in asg]

    def prev_required(asg, var):
        prev = [asg[x] for x in cp_vars + ["finish"] if x in asg and x != var]
        return max(prev) if prev else 0

    def domain_a(var, asg):
        if var.startswith("cp"):
            k = int(var[2:])
            lo = prev_required(asg, var)
            ideal = round(k * (L - 1) / (N_CHECKPOINTS + 1.6))
            return sorted(range(lo + 1, L), key=lambda p: (abs(p - ideal), p))
        if var == "finish":
            return list(range(L - 1, asg["cp10"], -1))
        last = max(stations_of(asg), default=0)
        return [p for p in station_order if p > last]

    def check_a(var, p, asg):
        if p in reserved:
            return "shortcut-interior"
        v = lap[p]
        st = stations_of(asg)
        if var.startswith("cp") or var == "finish":
            if p in st:
                return "occupied"
            prev = prev_required(asg, var)
            if p <= prev:
                return "order"
            remaining = (N_CHECKPOINTS - int(var[2:])) + 1 if var.startswith("cp") else 0
            free_after = sum(1 for q in range(p + 1, L) if q not in reserved and q not in st)
            if free_after < remaining:
                return "capacity"
            if var.startswith("cp"):
                if b.degree(v) > MAX_DEGREE:
                    return "max-degree"
                if dist(pts[v], pts[lap[prev]]) < MIN_CP_SPACING:
                    return "checkpoint-spacing"
            return None
        # fuel station: spacing in lap roads and in fuel between stations
        if any(min(abs(p - q), L - abs(p - q)) < 3 for q in st):
            return "station-spacing"
        last = max(st, default=None)
        if last is None:
            if lap_fuel(0, p) > 100 - MAX_STATION_GAP_FUEL:
                return "station-spacing"
        elif lap_fuel(last, p) > MAX_STATION_GAP_FUEL:
            return "station-spacing"
        if var == st_vars[-1] and lap_fuel(p, min(st + [p])) > MAX_STATION_GAP_FUEL:
            return "station-spacing"                     # wrap-around gap
        return None

    goal_a = None
    res_a = None
    gen = solve_steps(variables, domain_a, check_a, goal_a, NODE_LIMIT, emit)
    try:
        while True:
            step = next(gen)
            if emit:
                if "value" in step and isinstance(step["value"], int):
                    step = {**step, "vertex": lap[step["value"]], "stage": "A"}
                yield step
    except StopIteration as stop:
        res_a = stop.value
    stats["stageA"] = {"nodes": res_a.nodes, "backtracks": res_a.backtracks,
                       "prunes": res_a.prunes, "hitLimit": res_a.hit_limit}
    if not res_a.found:
        raise Reject("placement-A", res_a.summary(), stats)
    A = res_a.solution
    role: Dict[int, tuple] = {lap[0]: ("Start", None)}
    for k in range(1, N_CHECKPOINTS + 1):
        role[lap[A[f"cp{k}"]]] = ("Checkpoint", k)
    role[lap[A["finish"]]] = ("Finish", None)
    for s in st_vars:
        role[lap[A[s]]] = ("FuelStation", None)
    # 8 stage B: pickups, detour, dead end, obstacles ----------------------
    lapset = set(lap)
    sats = [v for v in pts if v not in lapset]
    branch_options = []                 # (satellite, lap index i) with a -> s -> b triangle
    for s in sats:
        for i in range(L - 1):
            a_, b_ = lap[i], lap[i + 1]
            if b.has(a_, s) and not b.has(s, b_) and s not in (a_, b_):
                branch_options.append((s, i))
            elif b.has(b_, s) and not b.has(s, a_):
                branch_options.append((s, i))
    rng.shuffle(branch_options)
    leaves = [v for v in sats if b.degree(v) == 1]
    pk_vars = [f"pickup{k}" for k in range(1, spec.n_pickups + 1)]
    ob_vars = [f"obstacle{k}" for k in range(1, spec.n_obstacles + 1)]
    vars_b = pk_vars + ["detour", "deadend"] + ob_vars

    def branch_edges(s, i):
        a_, b_ = lap[i], lap[i + 1]
        return (a_, s) if not b.has(a_, s) else (s, b_)       # the road to add

    def used_branches(asg):
        return [asg[x] for x in pk_vars + ["detour"] if x in asg]

    def domain_b(var, asg):
        if var in pk_vars or var == "detour":
            return branch_options
        if var == "deadend":
            used = {s for s, _ in used_branches(asg)}
            return sorted((v for v in leaves if v not in used),
                          key=lambda v: -min(dist(pts[v], pts[w]) for w in lap))
        roads = [k for k, r in b.roads.items() if r["kind"] in ("tree", "closing", "extra")]
        rng_local = random.Random(len(roads) * 7 + len(asg))
        rng_local.shuffle(roads)
        return roads

    bridge_cache = {}

    def current_bridges(asg):
        key = tuple(sorted(used_branches(asg)))
        if key not in bridge_cache:
            es = [(n, u, v) for n, (u, v) in enumerate(b.roads)]
            idx = {n: k for n, k in enumerate(b.roads)}
            for n, (s, i) in enumerate(key):
                u, v = branch_edges(s, i)
                es.append((10_000 + n, u, v))
            bridge_cache[key] = {idx[n] for n in bridges(pts, es) if n in idx}
        return bridge_cache[key]

    hops = hop_distances(pts, list(b.roads))

    def check_b(var, value, asg):
        if var in pk_vars or var == "detour":
            s, i = value
            for t, j in used_branches(asg):
                if t == s or j == i:
                    return "branch-distinct"
            u, v = branch_edges(s, i)
            if b.degree(u) >= MAX_DEGREE or b.degree(v) >= MAX_DEGREE:
                return "max-degree"
            if b.crosses_any(u, v) or any(crosses(pts[u], pts[v], pts[x], pts[y])
                                          for x, y in (branch_edges(*o) for o in used_branches(asg))):
                return "crossing"
            if var in pk_vars:
                for x in pk_vars:
                    if x in asg and min(abs(asg[x][1] - i), L - abs(asg[x][1] - i)) < 4:
                        return "pickup-spacing"
            return None
        if var == "deadend":
            return None
        u, v = value
        if value in current_bridges(asg):
            return "bridge"
        for x in ob_vars:
            if x in asg:
                p, q = asg[x]
                if min(hops[u].get(p, 99), hops[u].get(q, 99), hops[v].get(p, 99),
                       hops[v].get(q, 99)) < 3:
                    return "obstacle-spacing"
        return None

    res_b = None
    gen = solve_steps(vars_b, domain_b, check_b, None, NODE_LIMIT, emit)
    try:
        while True:
            step = next(gen)
            if emit:
                val = step.get("value")
                if isinstance(val, tuple) and len(val) == 2:
                    step = {**step, "stage": "B",
                            "vertex": val[0] if step["var"] != "deadend" else val}
                elif isinstance(val, int):
                    step = {**step, "stage": "B", "vertex": val}
                yield step
    except StopIteration as stop:
        res_b = stop.value
    stats["stageB"] = {"nodes": res_b.nodes, "backtracks": res_b.backtracks,
                       "prunes": res_b.prunes, "hitLimit": res_b.hit_limit}
    if not res_b.found:
        raise Reject("placement-B", res_b.summary(), stats)
    B = res_b.solution
    branches = {}
    for x in pk_vars + ["detour"]:
        s, i = B[x]
        u, v = branch_edges(s, i)
        b.add(u, v, "branch")
        attribute(b.key(u, v), "branch")
        branches[x] = (s, i)
        role[s] = ("NitroPickup", None) if x in pk_vars else ("Intersection", None)
    role[B["deadend"]] = ("DeadEnd", None)
    obstacles = {B[x] for x in ob_vars}
    # 9 assemble the JSON ---------------------------------------------------
    return _assemble(spec, rng, pts, lap, b, attrs, role, shortcuts, branches, obstacles,
                     A, stats)


def _assemble(spec, rng, pts, lap, b, attrs, role, shortcuts, branches, obstacles, A, stats):
    L = len(lap)
    # vertex ids: lap order first (Start = 0), then satellites
    order = list(lap) + sorted(v for v in pts if v not in set(lap))
    new_id = {old: i for i, old in enumerate(order)}
    vertices = []
    for old in order:
        t, cp = role.get(old, ("Intersection", None))
        x, y = pts[old]
        vertices.append({"id": new_id[old], "x": x, "y": y, "type": t,
                         "checkpointOrder": cp, "active": True})
    edges = []
    used = set()

    def emit_edge(u, v, directed=False, shortcut=False):
        key = b.key(u, v)
        used.add(key)
        a = attrs[key]
        e = {"id": len(edges), "from": new_id[u], "to": new_id[v], **a,
             "status": "Open", "isShortcut": shortcut, "directed": directed}
        if key in obstacles:
            e["obstaclePenalty"] = rng.choice((0.5, 0.75, 1.0))
            e["status"] = "Restricted"
        edges.append(e)
        return e["id"]

    main = [emit_edge(lap[i], lap[(i + 1) % L]) for i in range(L)]
    sc_ids = [emit_edge(lap[i], lap[j], directed=True, shortcut=True) for i, j in shortcuts]
    racing = {"main": main, "shortcuts": sc_ids, "detours": [], "pickups": []}
    for name, (s, i) in branches.items():
        a_, b_ = lap[i], lap[i + 1]
        directed = name == "detour"             # the detour branch is a one-way loop
        p1 = emit_edge(a_, s, directed=directed) if b.key(a_, s) not in used else \
            next(e["id"] for e in edges if {e["from"], e["to"]} == {new_id[a_], new_id[s]})
        p2 = emit_edge(s, b_, directed=directed) if b.key(s, b_) not in used else \
            next(e["id"] for e in edges if {e["from"], e["to"]} == {new_id[s], new_id[b_]})
        if name == "detour":
            racing["detours"].append({"edge": main[i], "path": [p1, p2]})
        else:
            racing["pickups"].append({"edge": main[i], "path": [p1, p2],
                                      "vertex": new_id[s], "benefit": rng.randint(2, 6)})
    for key in sorted(b.roads):
        if key not in used:
            emit_edge(*key)
    # deterministic event script (format of the race engine's EventQueue)
    detour_edge = racing["detours"][0]["edge"]
    plain = [m for m in main if m != detour_edge and not edges[m].get("obstaclePenalty")]
    events = [
        {"at": 12, "kind": "shortcut", "target": sc_ids[0], "value": False, "duration": 30},
        {"at": 25, "kind": "road_blockage", "target": detour_edge, "duration": 40},
        {"at": 40, "kind": "speed_restriction", "target": plain[len(plain) // 3], "duration": 15},
        {"at": 55, "kind": "oil_spill", "target": plain[2 * len(plain) // 3], "duration": 20},
    ]
    stats["roads"] = len(edges)
    stats["vertices"] = len(vertices)
    return {"name": spec.name, "vertices": vertices, "edges": edges,
            "racing": racing, "events": events}, stats
