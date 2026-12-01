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
different Start → Finish routes (Challenge 2 below). On the team circuits the full checkpoint-
ordered lap also changes with the preset: on **Twin Peaks** Safety picks a longer 2105.1-unit lap (lower difficulty/obstacle cost),
while the other three presets take the 1986.6-unit lap, and on **Hairpin
Drop** Speed and Economy take a 25-road lap (1541.8) while Balanced and Safety take a 26-road
lap (1597.0).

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

### Route Planner on the team circuits (screenshots in `report/screenshots/`)

All screenshots were taken from the running program (`py -m gui.route_planner data/<circuit>.json`).

| File | Shows |
|---|---|
| `m1_route_planner_lakeside_oval_2_to_17.png` | Lakeside Oval, vertex 2 → 17: the optimal Balanced route (cost 2.5458, distance 930, 11 roads), which is also the fewest-roads route, compared with 3 alternatives (cost 2.6819 to 2.8741), and the counters (33 expanded, 37 relaxed, 71 heap ops) |
| `m1_route_planner_twin_peaks_6_to_20.png` | Twin Peaks, vertex 6 → 20: optimal cost 2.0989 (977 distance, 10 roads) against 3 alternatives (2.3384 to 2.6220); 13 alternatives found within the documented limits |
| `m1_route_planner_hairpin_drop_bfs_vs_optimal.png` | Hairpin Drop, Start → checkpoint 5 with the reachable checkpoints overlay (0 unreachable): the cheapest route (Dijkstra, cost 1.4039, 11 roads) differs from the fewest-roads BFS route (cost 1.4611, 10 roads), so BFS minimises the number of roads, not cost |
| `m1_route_planner_hairpin_drop_astar_same_cost.png` | the same query with A*: same route and the same cost (1.4039), with 19 expanded vertices instead of 27 (22 relaxations instead of 29, 43 heap operations instead of 58) |
| `m1_route_planner_twin_peaks_full_lap.png` | Twin Peaks lap mode: a checkpoint-ordered plan through checkpoints 1 to 10, then the finish (cost 3.7853, 19 roads, 0 unreachable checkpoints) |
| `m1_route_planner_twin_peaks_full_lap_safety.png` | Twin Peaks full lap from Start under Safety: a longer lap (distance 2105, 21 roads, cost 3.6222) than the 1986.6 lap that Balanced, Speed and Economy choose (Challenge 2) |
| `m1_route_planner_twin_peaks_road_27_closed.png` | Twin Peaks, vertex 1 → 20 after right-clicking road 27 closed: the route is recalculated at once (cost 1.9066, 9 roads) and no longer uses road 27 |
| `m1_route_planner_hairpin_drop_full_lap_economy.png` | Hairpin Drop lap mode under the Economy preset (weights d0.20 t0.10 f0.55 r0.05 o0.10): cost 4.3247, 27 roads, fuel 65.1 |

---

## Testing (Member 1)

`python -m unittest discover -s tests -t . -p "test_m1_*.py" -v` runs **78 tests, all passing**
(screenshots: `report/screenshots/m1_tests_78_passing_part1.png` to `_part3.png`).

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

**Input.** Two groups of graphs:
* *Scaling set*: jittered-grid road networks (`make_grid_graph`, edge length = straight line ×
  1.0–1.4, so the coordinates are valid for the heuristic) with V ∈ {200, 500, 1000, 2000, 4000}
  at sparse and medium density.
* *Game circuits*: the three team circuits from Member 3's generator,
  `circuit_1_lakeside_oval` (37 vertices, 44 roads), `circuit_2_twin_peaks` (37, 44) and
  `circuit_3_hairpin_drop` (37, 42), plus the hand-made `sample_circuit` (18, 24). Their
  coordinates and costs are documented in the JSON files.

There are 8 seeded random (source, target) pairs per graph (7 on the sample circuit after
removing s = t), and every pair is run under the 5 cost models (4 presets + Distance). That
gives **555 Dijkstra/A* comparisons** in total, 120 of them on the three team circuits.

**Procedure.** First a correctness pass (A* cost vs Dijkstra cost), then for each pair and
algorithm one warm-up run and 5 timed runs. The counters are deterministic; the time is the
mean of the 5 runs. Timing includes heap and label initialisation and excludes graph and
cost-model construction. Same machine and environment as Experiment 1.

**Correctness.** A* returned the same optimal cost as Dijkstra in **555 of 555** comparisons
(`cost_mismatches = 0` in every row of `exp2_summary.csv`).

**Results: scaling set** (mean over 8 pairs; chart `exp2_expanded.png`):

| Graph | V | Preset | h ratio | Dijkstra expanded | A* expanded | saving |
|---|---|---|---|---|---|---|
| grid-sparse | 4000 | Distance | 0.00483 | 1712.6 | 504.8 | 71 % |
| grid-sparse | 4000 | Balanced | 0.00237 | 1728.2 | 798.2 | 54 % |
| grid-sparse | 4000 | Safety | 0.00063 | 1824.8 | 1249.0 | 32 % |
| grid-medium | 4000 | Distance | 0.00370 | 1749.5 | 392.5 | 78 % |
| grid-medium | 4000 | Balanced | 0.00180 | 1783.4 | 714.1 | 60 % |
| grid-medium | 4000 | Safety | 0.00048 | 1827.5 | 1028.8 | 44 % |

A* expanded fewer vertices for all 400 grid comparisons. Its mean runtime at V = 4000 was
lower for every preset except sparse Safety (25.1 ms vs 21.0 ms).

**Results: game circuits** (mean over 8 pairs; full data in `exp2_summary.csv`, raw in `exp2_raw.csv`):

| Circuit | Preset | Dijkstra expanded | A* expanded | Dijkstra ms | A* ms | A* fewer/equal/more |
|---|---|---|---|---|---|---|
| Lakeside Oval | Balanced | 17.6 | 11.8 | 0.127 | 0.141 | 8/0/0 |
| Lakeside Oval | Distance | 17.6 | 8.4 | 0.171 | 0.131 | 8/0/0 |
| Lakeside Oval | Safety | 16.0 | 14.4 | 0.123 | 0.138 | 7/1/0 |
| Twin Peaks | Balanced | 17.2 | 11.6 | 0.115 | 0.122 | 8/0/0 |
| Twin Peaks | Distance | 17.0 | 9.6 | 0.173 | 0.152 | 8/0/0 |
| Twin Peaks | Safety | 17.5 | 16.5 | 0.250 | 0.287 | 6/2/0 |
| Hairpin Drop | Balanced | 21.5 | 14.5 | 0.198 | 0.153 | 8/0/0 |
| Hairpin Drop | Distance | 21.8 | 12.5 | 0.140 | 0.135 | 8/0/0 |
| Hairpin Drop | Safety | 23.0 | 19.4 | 0.161 | 0.218 | 7/1/0 |
| sample circuit | Balanced | 10.0 | 6.7 | 0.107 | 0.106 | 7/0/0 |
| sample circuit | Safety | 11.4 | 10.0 | 0.102 | 0.131 | 5/2/0 |

Across all 5 presets on the three team circuits, A* expanded fewer vertices in 116 of 120
comparisons and the same number in 4, and never more.

**When A* expands fewer, equal or more vertices.**
* **Fewer.** This was the most common result. The saving depends directly on how tight the
  heuristic is. The Distance preset has the largest cost-per-length ratio, so A* saved 70–78 %
  of the expansions on the large grids and 43–52 % on the game circuits. Safety's cost is
  dominated by difficulty and obstacles, which straight-line distance cannot bound well, so its
  ratio is about 7–8× smaller and the saving drops to 32–44 % on the grids and 6–16 % on the
  circuits.
* **Equal.** This happened 9 times in total, all on the small game tracks (4 on the team
  circuits, all under Safety, and 5 on the sample circuit). With a weak heuristic, or a target close to the source, A* explores the same set
  that Dijkstra does.
* **More.** No case occurred in the 555 runs, and this is expected. Our heuristic is
  consistent, so A* expands only vertices with f < C\* plus ties at f = C\*. Every such vertex
  also has g < C\*, so Dijkstra expands it too; A* can only expand more through tie-breaking.
  With an admissible but **inconsistent** heuristic, A* can expand more. In the 4-vertex example
  in `test_inconsistent_but_admissible_heuristic_still_optimal`, A* expands 5 vertices
  (1 reopening, 11 heap ops) against Dijkstra's 4 (10 heap ops), and both find cost 1.25.
* **Runtime vs expansions.** On the 37-vertex game circuits both algorithms finish in about
  0.1–0.3 ms, so the saved expansions are worth little. A* is sometimes slower there,
  especially under Safety (for example Hairpin Drop, 0.218 vs 0.161 ms), because every
  relaxation also computes a square root for the heuristic. The advantage only shows clearly
  on large maps.

**Limitations.** Each graph has only 8 random pairs, and timings are Python wall-clock times
with run-to-run noise of about ±20 % (the grid timings moved by that much between two full
runs, while the counters were identical). The heuristic ratio is a global minimum, so one
cheap, long edge weakens it for the whole map.

**Conclusion.** Both algorithms are optimal on every tested instance, including all three game
circuits. During a race, the game circuits are small enough that either algorithm re-plans a
full lap in well under a millisecond. A* is the better choice for larger maps under the
Distance, Speed, Balanced and Economy presets; for Safety on small circuits, Dijkstra is just
as good. The game uses Dijkstra by default, and the Route Planner can switch to A* (key A).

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
example, the Speed route costs 0.923 under Speed but 1.294 under Economy.

**Full checkpoint-ordered lap on the team circuits** (`planRoute` from Start through checkpoints
1–10 to Finish, from `ch2_presets.csv`):

| Circuit | Balanced | Speed | Economy | Safety | Distinct laps |
|---|---|---|---|---|---|
| Lakeside Oval | 1659.7 / 19 roads | same | same | same | 1 |
| Twin Peaks | 1986.6 / 21 | 1986.6 / 21 | 1986.6 / 21 | **2105.1 / 21** | 2 |
| Hairpin Drop | 1597.0 / 26 | **1541.8 / 25** | **1541.8 / 25** | 1597.0 / 26 | 2 |
| sample circuit | 1350.0 / 12 | 1350.0 / 12 | **1323.7 / 11** | 1350.0 / 12 | 2 |

(distance / number of roads). On Lakeside Oval one lap is best under every preset: its
alternatives are both longer and harder, so no weighting prefers them. That is a property of the
track, and it is still a valid result, because a scalarised optimum has to change only when the
trade-off actually exists. The Route Planner screenshot `m1_route_planner_hairpin_drop_full_lap_economy.png`
shows the Economy lap.

**How changing the weights changes the route.** We move the weights linearly from one preset
to another, w(α) = (1 − α)·w_P + α·w_Q with α from 0 to 1 in steps of 0.05, and record the
Dijkstra route. The chosen route changes at clear thresholds, for example Balanced → Speed at
α = 0.50, Balanced → Economy at α = 0.35, and Speed → Safety first at α = 0.30 (to the
Balanced route) and then at α = 0.90 (to the Safety route). Between thresholds the route stays
the same even though its cost changes smoothly.

**Limitations of a single weighted scalar cost.**
1. *Only supported Pareto routes can be found.* Minimising a weighted sum returns only routes
   on the convex hull of the Pareto front. A balanced compromise route that lies in a
   non-convex dent of the front is never chosen by **any** weights. On our five test tracks,
   `ch2_pareto.csv` compares the bounded DFS enumeration plus every route a weighting chose, and
   finds every Pareto-optimal route among the chosen ones. This is a property of these tracks,
   not a guarantee. (On Lakeside Oval the enumeration stopped at its 50-route limit, so that
   check covers only part of the route set.)
2. *Weights are not intuitive.* Because of normalisation, a weight of 0.6 on time does not mean
   "time is 60 % of what matters". The effect depends on the reference maxima. Changing
   D_ref by adding one very long road changes every route decision.
3. *No hard constraints.* A weighted sum cannot say "never use more than 40 fuel". A route can
   win on cost while breaking a fuel budget. In the game, Member 2's refuelling DP and race
   rules enforce these constraints, not the router.
4. *Units are traded off implicitly.* One unit of normalised difficulty is treated as
   interchangeable with one unit of normalised time. This is a modelling choice, not a fact, so
   we expose the presets and the cost breakdown to the player instead of hiding them.
