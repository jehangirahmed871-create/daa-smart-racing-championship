# Member 1 (Navigator) report sections

These are Member 1's parts of the technical report: Section 4.1 (graph and cost model),
Section 5 Act 1 (BFS/DFS) and Act 2 (Dijkstra/A*), the integration points, the Member 1
testing summary, Experiments 1 and 2, and Advanced Challenge 2. Member 3 compiles them into
the final PDF. All numbers come from the files in `experiments/results/` and can be
regenerated with the commands in the README.

---

## 4.1 Graph model, cost normalisation and weights

### Graph representation
Each circuit is a graph G = (V, E). Intersections, checkpoints, Start, Finish, fuel stations,
nitro pickups and dead-end tips are vertices; roads are edges. The graph is stored as
**adjacency lists** (`graph/graph.py`): `vertices: {id -> Vertex}`, `edges: {id -> Edge}`,
and `_adj[u]`, the list of edge ids incident to (undirected) or leaving (directed) `u`.
Memory is O(V + E). An adjacency matrix would cost O(V²) memory, which is wasteful for road
networks where the average degree is between 2 and 4.

| Vertex field | Use |
|---|---|
| `id` | unique integer |
| `x, y` | map coordinates, used for drawing and for the A* heuristic |
| `type` | Start, Finish, Checkpoint, Intersection, FuelStation, NitroPickup, DeadEnd |
| `checkpointOrder` | 1..k for mandatory checkpoints, otherwise `None` (validated: unique, ≥ 1) |
| `active` | whether a FuelStation or NitroPickup currently offers its service |

| Edge field | Use |
|---|---|
| `id`, `from`, `to` | events refer to an edge by id |
| `distance`, `baseTime`, `fuelCost` | non-negative base values (validated on load) |
| `difficulty` | integer 1..5 |
| `status` | Open, Blocked or Restricted |
| `isShortcut`, `directed` | shortcut flag; one-way road if `directed` is true |
| `timeFactor`, `extraDifficulty`, `obstaclePenalty` | dynamic modifiers set by events (Member 2) |

**Dynamic updates without rebuilding.** `blockEdge`, `unblockEdge`, `setRestricted`,
`setEdgeEffects` and `setVertexActive` change one record in O(1). The adjacency lists are never
rebuilt; the neighbour iterator simply skips Blocked edges. Restricted edges stay in the search
with worse effective values. An inactive service vertex can still be driven through; only its
service is unavailable.

**Effective values** (shared with Member 2's race engine, so the router and the engine agree):

* effective time = baseTime × timeFactor
* effective difficulty = min(5, difficulty + extraDifficulty)
* effective fuel = fuelCost × (1 + 0.1 × (effective difficulty − 1))

Modifiers can only make an edge worse (timeFactor ≥ 1, extra difficulty ≥ 0, penalty ≥ 0).

### Scalar cost and normalisation (`graph/cost.py`)

cost(e) = w_d·D + w_t·T + w_f·F + w_r·R + w_o·O

| Term | Normalised as | Reference value |
|---|---|---|
| D | distance / D_ref | D_ref = largest edge distance in the circuit |
| T | effectiveTime / T_ref | T_ref = largest edge baseTime |
| F | effectiveFuel / F_ref | F_ref = largest fuelCost × 1.4 (worst difficulty multiplier) |
| R | (effectiveDifficulty − 1) / 4 | 0 for easy, 1 for hardest |
| O | obstaclePenalty / 1 | penalty is already on a 0..1 scale |

Each base-state edge therefore has every term in [0, 1], so no criterion dominates only
because of its unit. The reference values are computed **once from static edge data**, so a
closure or oil spill on one road never changes the cost of an untouched road.

**Weights (all ≥ 0, each preset sums to 1):**

| Preset | w_d | w_t | w_f | w_r | w_o | Rationale |
|---|---|---|---|---|---|---|
| Balanced | .25 | .25 | .20 | .15 | .15 | moderate weight on every criterion |
| Speed | .20 | .60 | .05 | .05 | .10 | time dominates, fuel nearly ignored |
| Economy | .20 | .10 | .55 | .05 | .10 | fuel dominates |
| Safety | .05 | .10 | .05 | .40 | .40 | difficulty and obstacles dominate |
| Distance (internal) | 1 | 0 | 0 | 0 | 0 | used only by Opponent 3 (minimum distance) |

Because every weight and every term is non-negative, every edge cost is non-negative, which is
the condition Dijkstra needs. The weight constructor rejects negative or non-finite weights.

**Displayed cost equals optimised cost.** The Route Planner, `RouteResult.cost` and the
router all call the same function, `CostModel.edge_cost`. A unit test
(`test_costs_non_negative_and_displayed_equals_optimised`) checks this.

**Presets pick different routes.** On `data/demo_presets.json` the four presets choose four
different Start → Finish routes (Challenge 2 below). On `data/sample_circuit.json` the full-lap
plan under Economy uses an 11-edge route (1323.7 distance, 186.92 fuel) while the other presets
use a 12-edge route (1350.0 distance, 1151.9 time).

---

## Act 1: Circuit Explorer (BFS and DFS)

### BFS (`graph/traversal.py: bfs, bfs_steps`)
Purpose: reachability from any start vertex and the path with the fewest roads.

```
BFS(G, s, t):
    dist[s] = 0; parent[s] = none; Q = [s]
    while Q not empty:
        u = Q.popleft()                         # expanded
        if u == t: break
        for (e, v) in G.neighbours(u):          # skips Blocked edges, honours one-way
            examined += 1
            if v not in dist:
                dist[v] = dist[u] + 1; parent[v] = (u, e); Q.append(v)
    if t not in dist: return "unreachable"      # reported, no exception, no loop
    return path rebuilt from parent
```

*Correctness.* BFS removes vertices in non-decreasing order of `dist`, so the first time `v` is
discovered it is reached through the fewest edges. A vertex is enqueued once, so the loop
always ends.
*Complexity.* O(V + E) time and O(V) extra space (queue, dist, parent).
*Note.* BFS minimises the number of edges, not distance. In the spec example (direct S–T of
length 10 against S–A–B–T, three edges of length 2) BFS returns S–T. The test
`test_min_edges_not_min_distance` checks exactly this.

### DFS (`dfs, has_cycle, weak_components, find_dead_ends, alternative_routes`)
DFS is iterative, using an explicit stack, so deep tracks never reach Python's recursion
limit (`test_deep_path_has_no_recursion_limit`).

* **Traversal / forest**: white-grey-black colouring, discovery and finish times. O(V + E).
* **Cycle detection**: in a directed graph, a back edge to a grey vertex means a cycle. In an
  undirected graph, any edge to an already visited vertex other than the one through the
  parent edge means a cycle. Parallel roads count as a cycle; a single road used both ways
  does not.
* **Connected components**: weak components, found with DFS from every unvisited vertex.
* **Dead ends**: defined as a *non-mandatory vertex from which the finish cannot be reached
  without reversing*. This is computed as the union of (a) vertices with no directed path to
  the Finish, found by reverse BFS, which honours one-way roads and closures, and (b) vertices
  in pendant branches, found by repeatedly peeling degree ≤ 1 non-protected vertices.
  Start, Finish and checkpoints are never reported, so a spur that ends in a mandatory
  checkpoint is not a dead end. Both parts run in O(V + E).
* **Alternative routes**: a simple Start → Finish path whose edge sequence differs from the main
  route by at least one edge. One DFS costs O(V + E), but listing **all** simple paths can be
  exponential, so three documented limits apply: `max_routes = 10`,
  `max_edges = V − 1` and `max_expansions = 200 000`. The search is pruned to vertices that can
  still reach the destination (reverse BFS), which removes dead branches without losing any
  valid route. The result says whether a limit cut the search short.

| Algorithm | Role | Structures | Time | Extra space |
|---|---|---|---|---|
| BFS | reachability, min-edge path | queue, dist, parent | O(V+E) | O(V) |
| DFS | traversal, cycles, components, dead ends | stack, colour, discovery/finish | O(V+E) | O(V) |
| Alternative routes | bounded enumeration | stack, on-path set | exponential worst case, capped | O(V) |

---

## Act 2: Route optimisation (Dijkstra and A*)

### Dijkstra (`graph/routing.py: dijkstra, dijkstra_steps`)
Uses the shared counted binary min-heap (`common/heap.py`) with lazy deletion of stale entries
and keys `(cost, sequence)` so that ties are broken deterministically.

```
DIJKSTRA(G, s, t, model):
    d[s] = 0; push (0, s)
    while heap not empty:
        (du, u) = pop()
        if u closed: continue                   # stale entry
        close u; expanded += 1
        if u == t: break
        for (e, v) in G.neighbours(u):
            examined += 1
            nd = du + model.edge_cost(e)        # >= 0
            if nd < d[v]: d[v] = nd; parent[v] = (u, e); push (nd, v); relaxed += 1
```

*Correctness.* With non-negative edge costs, the vertex popped with the smallest label has its
final shortest distance (the standard exchange argument). Unit tests compare it with an
independent Bellman-Ford on random graphs.
*Complexity.* O((V + E) log V) with a binary heap; O(V + E) extra space, since lazy deletion
can leave up to E heap entries.

### A* (`astar, astar_steps`)
f(v) = g(v) + h(v), with **h(v) = ratio × euclid(v, target)**, where
ratio = min over edges of baseCost(e) / straightLine(e), multiplied by (1 − 1e-9) to guard
against floating-point rounding.

* **Admissible**: any path P from v to t has cost(P) = Σ cost(e) ≥ ratio·Σ euclid(e) ≥
  ratio·euclid(v, t), by the triangle inequality.
* **Consistent**: h(u) ≤ ratio·euclid(u,v) + h(v) ≤ cost(u,v) + h(v).
* Events only make edges more expensive, so the ratio stays a valid lower bound during the
  race. It is recomputed only when the graph structure changes.
* If any edge has zero cost per unit of length, the ratio is 0 and A* falls back to h = 0,
  which behaves like Dijkstra.
* **Reopening**: with the consistent heuristic above, no closed vertex is ever improved, so no
  reopening occurs (`test_no_reopening_with_consistent_heuristic`). The implementation still
  supports reopening, counted in `reopened`, for custom heuristics that are admissible but
  inconsistent, and a test checks that it stays optimal in that case.

Counters recorded for every run: expanded vertices, relaxed edges (improving relaxations
only), examined edges, heap operations (pushes + pops), visited, reopened, path cost and time
in ms.

### Checkpoint-ordered routing (`plan_route`, `Navigator.planRoute(racer)`)
```
PLAN_ROUTE(G, current, k, model):
    legs = []
    for target in [checkpoint k, k+1, ..., last checkpoint, Finish]:
        leg = DIJKSTRA_or_ASTAR(G, current, target, model)
        if not leg.found: return found=False, failed_leg=(current, target)
        legs.append(leg); current = target
    return concatenation of legs, total cost = sum of leg costs
```
Each leg is optimal, and the route cannot skip a mandatory checkpoint because every leg ends at
the next required one. After a closure or cost change, Member 2's race loop calls `planRoute`
again from the racer's **current** vertex and next checkpoint. The graph has already been
updated, so the new plan avoids the closure at once and the race does not restart. If a leg is
unreachable, `failed_leg` tells the race engine which leg failed, so it can apply the shared
recovery policy (wait, reroute or DNF).

| Algorithm | Role | Complexity |
|---|---|---|
| Dijkstra | optimal path, non-negative costs | O((V+E) log V) |
| A* | heuristic-guided optimal path | worst case the same as Dijkstra; usually fewer expansions |
| planRoute | checkpoint-ordered lap | (k+1) × one search |

---

## Integration points (where Member 1 code runs in the game)

| Caller | Call | Purpose |
|---|---|---|
| Route Planner screen (`gui/route_planner.py`) | `bfs`, `dijkstra`/`astar`, `alternativeRoutes`, `reachability`, `planRoute` | inspect the graph, reachable checkpoints, compare candidate routes and costs |
| Race engine (Member 2) | `planRoute(racer, preset)` after each batch of same-time events | route recalculation after closures |
| Race events (Member 2) | `blockEdge`, `unblockEdge`, `setEdgeEffects`, `setVertexActive` | apply event effects to the shared graph |
| Opponent 3 (Member 2) | `shortestPath(..., preset="Distance")` | minimum-distance strategy |
| Track validator (Member 3) | `bfs`, `reachability`, `deadEnds`, `alternativeRoutes`, `planRoute` | ordered-checkpoint reachability, at least 2 routes, lap return |
| Algorithm Lab (Member 3) | `bfsSteps`, `dfsSteps`, `dijkstraSteps`, `astarSteps`, `planRouteSteps` | step-by-step view using the **same** generator the gameplay functions run to completion |

---

## Testing (Member 1)

`python -m unittest discover -s tests -t . -p "test_m1_*.py" -v` runs **78 tests, all passing**
(screenshot: `report/screenshots/01_tests_78_passing.png`).

| Spec 9.1 item | Test(s) |
|---|---|
| single vertex | `test_single_vertex`, `test_single_vertex_and_source_equals_target` |
| disconnected | `test_components`, `test_unreachable_target_no_crash` |
| cyclic | `test_cycle_detection`, `test_directed_cycle_vs_dag`, `test_parallel_roads_form_a_cycle_but_one_road_does_not` |
| branching / dead end | `test_spur_is_dead_end_but_checkpoint_spur_is_not`, `test_one_way_trap_cannot_reach_finish`, `test_closure_creates_dead_end` |
| directed and undirected | `test_undirected_and_directed_neighbors`, `test_directed_edges`, `test_directed_edges_respected` |
| source = target | `test_source_equals_target`, `test_unreachable_and_same_vertex` |
| unreachable target | `test_unreachable_and_bad_ids`, `test_unreachable_checkpoint_reports_failed_leg` |
| blocked edge | `test_blocked_edge_excluded_and_recalculation`, `test_blocked_edge_breaks_reachability` |
| equal-cost paths | `test_equal_cost_paths_are_deterministic` |
| zero-weight edges | `test_zero_weight_edges`, `test_zero_ratio_falls_back_to_dijkstra_behaviour` |
| long routes | `test_long_route`, `test_deep_path_has_no_recursion_limit` |
| immediate recalculation | `test_closure_forces_detour_but_keeps_order`, `test_closing_a_road_recalculates_and_reopening_restores` |
| BFS minimum edge count | `test_min_edges_not_min_distance` (S–T vs S–A–B–T), `test_matches_reference_on_random_graphs` |
| Dijkstra optimal | `test_optimal_vs_bellman_ford_random` |
| A* equals Dijkstra | `test_same_cost_as_dijkstra_random`, `test_same_cost_after_dynamic_changes` |

The reference algorithms used for checking live in `tests/m1_helpers.py` and are written
independently of the production code.

---

## Experiment 1: BFS and DFS

**Objective.** Measure how BFS and DFS runtime, visited vertices and examined edges grow with
graph size and density, and compare the growth with O(V + E).

**Environment.** Windows 11, CPython 3.14.7, Intel x86-64 laptop CPU (Family 6 Model 78). All
runs were made on the same machine in one session.

**Input.** `experiments/graphgen.make_grid_graph(n, density, seed=1)` builds connected
jittered-grid road networks with V ∈ {500, 1000, 2000, 4000, 8000, 16000} at three
densities: sparse (E ≈ 2V, grid roads only), medium (E ≈ 4V, plus diagonals) and dense
(E = 8V, plus random local chords). BFS and DFS run on the same instance, with source = vertex 0.

**Procedure.** For each (algorithm, density, size): correctness checks first, kept separate
from timing, then one warm-up run and 5 timed runs with garbage collection before each run.
The time covers only the algorithm call, including its own queue, stack and visited
initialisation. Graph construction, checks, rendering and file I/O are excluded.

**Correctness checks (all passed).** BFS levels equal an independent unit-weight Dijkstra for
every vertex. DFS component count equals the BFS component count. The DFS cycle flag equals
(E > V − components), which is exact for undirected graphs.

**Results** (`exp1_summary.csv`, raw runs in `exp1_raw.csv`, chart `exp1_runtime.png`):

| Density | V | E | BFS mean ms | DFS mean ms | visited | examined edges | BFS µs per (V+E) |
|---|---|---|---|---|---|---|---|
| sparse | 500 | 955 | 4.28 | 4.71 | 500 | 1 910 | 2.94 |
| sparse | 4 000 | 7 873 | 26.28 | 40.05 | 4 000 | 15 746 | 2.21 |
| sparse | 16 000 | 31 747 | 90.00 | 146.83 | 16 000 | 63 494 | 1.88 |
| medium | 500 | 1 868 | 7.17 | 9.51 | 500 | 3 736 | 3.03 |
| medium | 4 000 | 15 622 | 38.35 | 56.79 | 4 000 | 31 244 | 1.95 |
| medium | 16 000 | 63 244 | 114.24 | 150.31 | 16 000 | 126 488 | 1.44 |
| dense | 500 | 4 000 | 6.55 | 11.17 | 500 | 8 000 | 1.46 |
| dense | 4 000 | 32 000 | 67.65 | 81.47 | 4 000 | 64 000 | 1.88 |
| dense | 16 000 | 128 000 | 412.83 | 388.08 | 16 000 | 256 000 | 2.87 |

**Interpretation.**
* The operation counts match the theory exactly. Each traversal visits all V vertices (the graphs
  are connected) and examines each undirected edge twice, once from each end, so examined
  edges = 2E in every row.
* Measured time per (V + E) stays within a narrow band of about 1.2–4.0 µs while V + E grows
  about 100 times, from 1 455 to 144 000. This is consistent with linear O(V + E) growth.
  We do not claim the complexity from timings alone; the exact counter values above are the
  stronger evidence.
* DFS is usually slower than BFS in wall-clock time (by 3 % up to about 2.4×, and slightly
  faster in the largest dense case). Both do the same amount of work,
  but the iterative DFS keeps an iterator per stack frame and maintains discovery and finish
  times and colours, so it has a larger constant factor.
* The largest dense case (V = 16 000, E = 128 000) shows a higher per-element cost and a larger
  gap between mean and median (412.8 vs 325.4 ms). This is consistent with cache and memory
  effects and timing noise, not with a change in growth rate.

**Limitations.** Python timings include interpreter overhead and vary by roughly ±20 % between
runs (see `std_ms`). The graphs are grid-like road networks, not adversarial inputs.
**Conclusion.** BFS and DFS do Θ(V + E) work, and their measured runtime grows roughly
linearly in V + E for sparse, medium and dense graphs.

---

## Experiment 2: Dijkstra vs A*

**Objective.** Compare Dijkstra and A* on the same instances and cost model: runtime, expanded
vertices, relaxed edges, heap operations and final path cost.

**Input.** Jittered-grid road networks (`make_grid_graph`, edge length = straight line ×
1.0–1.4, so the coordinates are valid for the heuristic) with V ∈ {200, 500, 1000, 2000, 4000}
at sparse and medium density, plus the hand-made `sample_circuit.json` (18 vertices,
24 edges). There are 8 seeded random (source, target) pairs per graph (7 on the sample circuit
after removing s = t), and every pair is run under the 5 cost models (4 presets + Distance).
That gives **435 Dijkstra/A* comparisons**.

**Procedure.** First a correctness pass (A* cost vs Dijkstra cost), then for each pair and
algorithm one warm-up run and 5 timed runs. The counters are deterministic; the time is the
mean of the 5 runs. Timing includes heap and label initialisation and excludes graph and
cost-model construction.

**Correctness.** A* returned the same optimal cost as Dijkstra in **435 of 435** comparisons
(`cost_mismatches = 0` in every row of `exp2_summary.csv`).

**Results** (mean over the pairs; full data in `exp2_summary.csv` and `exp2_raw.csv`, chart
`exp2_expanded.png`):

| Graph | V | Preset | h ratio | Dijkstra expanded | A* expanded | Dijkstra ms | A* ms | A* fewer/equal/more |
|---|---|---|---|---|---|---|---|---|
| grid-sparse | 4000 | Distance | 0.00483 | 1712.6 | 504.8 | 26.87 | 14.24 | 8/0/0 |
| grid-sparse | 4000 | Balanced | 0.00237 | 1728.2 | 798.2 | 29.85 | 19.94 | 8/0/0 |
| grid-sparse | 4000 | Safety | 0.00063 | 1824.8 | 1249.0 | 29.09 | 26.38 | 8/0/0 |
| grid-medium | 4000 | Distance | 0.00370 | 1749.5 | 392.5 | 59.71 | 19.92 | 8/0/0 |
| grid-medium | 4000 | Balanced | 0.00180 | 1783.4 | 714.1 | 44.00 | 25.82 | 8/0/0 |
| grid-medium | 4000 | Safety | 0.00048 | 1827.5 | 1028.8 | 88.27 | 69.09 | 8/0/0 |
| grid-sparse | 200 | Safety | 0.00071 | 117.1 | 99.1 | 2.23 | 2.53 | 8/0/0 |
| sample_circuit | 18 | Balanced | 0.00203 | 10.0 | 6.7 | 0.163 | 0.174 | 7/0/0 |
| sample_circuit | 18 | Safety | 0.00055 | 11.4 | 10.0 | 0.205 | 0.221 | 5/2/0 |

**When A* expands fewer, equal or more vertices.**
* **Fewer.** This was the most common result on the grid networks. The saving depends directly
  on how tight the heuristic is. The Distance preset has the largest cost-per-length ratio, so
  A* expanded 70–78 % fewer vertices at V = 4000. Safety's cost is dominated by difficulty
  and obstacles, which straight-line distance cannot bound well, so its ratio is about 8×
  smaller and the saving drops to roughly 30–45 %.
* **Equal.** On the small sample circuit, 5 of the 35 pair–preset combinations expanded the same
  number of vertices. With a weak heuristic, or a target close to the source or to the left of
  the search frontier, A* explores the same set Dijkstra does.
* **More.** No case occurred in the 435 runs, and this is expected. Our heuristic is
  consistent, so A* expands only vertices with f < C\* plus ties at f = C\*. Every such vertex
  also has g < C\*, so Dijkstra expands it too; A* can only expand more through tie-breaking.
  With an admissible but **inconsistent** heuristic, A* can expand more. In the 4-vertex example
  in `test_inconsistent_but_admissible_heuristic_still_optimal`, A* expands 5 vertices
  (1 reopening, 11 heap ops) against Dijkstra's 4 (10 heap ops), and both find cost 1.25.
* **Runtime vs expansions.** Fewer expansions do not always mean less time. On tiny graphs, and
  with Safety's weak heuristic (for example sparse V = 200, Safety: 2.53 ms for A* vs 2.23 ms for
  Dijkstra), the extra square root per relaxation costs more than the expansions it saves.

**Limitations.** Each graph has only 8 random pairs, and timings are Python wall-clock times.
The heuristic ratio is a global minimum, so one cheap, long edge weakens it for the whole map.
**Conclusion.** Both algorithms are optimal on every tested instance. A* is the better choice
for the Distance, Speed, Balanced and Economy presets on larger maps. For Safety on small
circuits, Dijkstra is just as good.

---

## Advanced Challenge 2: Multi-objective route presets

`python -m experiments.challenge2_presets` writes `ch2_presets.csv`, `ch2_cross_costs.csv`,
`ch2_sweep.csv`, `ch2_pareto.csv` and `ch2_sweep.png`. The Route Planner screen shows the
same comparison live (keys 1–4 switch presets).

**Different presets choose different routes** (`demo_presets.json`, Start 0 → Finish 5):

| Preset | Route | Distance | Time | Fuel | Σ difficulty×dist |
|---|---|---|---|---|---|
| Balanced | 0-4-5 | 100 | 90 | 33.0 | 200 |
| Speed | 0-1-5 | 80 | 60 | 56.0 | 400 |
| Economy | 0-3-5 | 110 | 100 | 19.2 | 330 |
| Safety | 0-2-5 | 140 | 140 | 50.0 | 140 |

Each route costs least under its own preset (the diagonal of `ch2_cross_costs.csv`). For
example, the Speed route costs 0.923 under Speed but 1.294 under Economy. On the sample circuit,
the Economy full-lap plan uses a different 11-edge route (1323.7 distance, 186.92 fuel) from the
12-edge route the other presets choose.

**How changing the weights changes the route.** We move the weights linearly from one preset
to another, w(α) = (1 − α)·w_P + α·w_Q with α from 0 to 1 in steps of 0.05, and record the
Dijkstra route. The chosen route changes at clear thresholds, for example Balanced → Speed at
α = 0.50, Balanced → Economy at α = 0.35, and Speed → Safety first at α = 0.30 (to the
Balanced route) and then at α = 0.90 (to the Safety route). Between thresholds the route stays
the same even though its cost changes smoothly.

**Limitations of a single weighted scalar cost.**
1. *Only supported Pareto routes can be found.* Minimising a weighted sum returns only routes
   on the convex hull of the Pareto front. A balanced compromise route that lies in a
   non-convex dent of the front is never chosen by **any** weights. Our enumeration
   (`ch2_pareto.csv`) found that every Pareto-optimal route was reachable on these two circuits,
   but this is a property of these tracks, not a guarantee.
2. *Weights are not intuitive.* Because of normalisation, a weight of 0.6 on time does not mean
   "time is 60 % of what matters". The effect depends on the reference maxima. Changing
   D_ref by adding one very long road changes every route decision.
3. *No hard constraints.* A weighted sum cannot say "never use more than 40 fuel". A route can
   win on cost while breaking a fuel budget. In the game, Member 2's refuelling DP and race
   rules enforce these constraints, not the router.
4. *Units are traded off implicitly.* One unit of normalised difficulty is treated as
   interchangeable with one unit of normalised time. This is a modelling choice, not a fact, so
   we expose the presets and the cost breakdown to the player instead of hiding them.
