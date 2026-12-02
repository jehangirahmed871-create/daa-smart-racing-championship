# Smart Racing Championship

Design and Analysis of Algorithms, Fall 2026, Section SE-C.
Jehangir Ahmed 24I-3143 (Member 1, Navigator), Ahmed Tanweer 23I-3019 (Member 2, Strategist),
Abdul Wadood 24I-3055 (Member 3, Architect).

**Submission contents.** Windows executable (`executable/`), source code and game (`main.py`, `graph/`, `race/`, `trackgen/`,
`championship/`, `gui/`, `common/`), circuit data (`data/`), tests (`tests/`), experiment scripts
with raw and summary results and charts (`experiments/`, `experiments/results/`), and the
technical report `report/Smart_Racing_Championship_Report.pdf` (rebuild it with
`py report/build_report.py`; screenshots are in `report/screenshots/`).

## Play the game

* **Without Python (Windows):** double-click `executable/SmartRacingChampionship.exe` (included in the
  submission ZIP; rebuild it with `build_exe.bat`).
* **From source:** double-click `run_game.bat`, or run `python main.py` (setup below).

## Setup
Python 3.10+ (tested with 3.14). Install the libraries once:

    python -m pip install -r requirements.txt

Windows: use `py` instead of `python`, run every command from this folder (the one with
`main.py`), and install the GUI library as `pygame-ce` (not `pygame`).

Member 1 supplies the Navigator, Route Planner screen and Experiments 1–2.
Member 2 supplies the headless race engine, opponent strategies, resource planners and race events.
Member 3 supplies track generation, ranking, the championship, the Main Menu, Algorithm Lab and dashboard.

## Run
    python main.py                                                       # Main Menu and all game modes
    python -m unittest discover -s tests -t .                            # All tests
    python -m unittest discover -s tests -t . -p "test_m1_*.py" -v     # 78 tests
    python -m experiments.exp1_bfs_dfs                                  # Experiment 1
    python -m experiments.exp2_dijkstra_astar                           # Experiment 2
    python -m experiments.challenge2_presets                            # Challenge 2 (presets + weight sweep)
    python -m experiments.graphgen                                      # rewrite data/*.json
    python -m gui.route_planner [data/sample_circuit.json]              # Route Planner screen (needs pygame-ce)

## Member 2 experiments

Run the two studies from the repository root with Python 3.10 or newer.

```bash
python -m experiments.exp3_dp_greedy
python -m experiments.exp4_event_queue
```

Each command checks correctness, performs a warm-up, measures seven runs per case and writes CSVs to `experiments/results/`. With matplotlib installed it also generates a chart. Use `--output-dir` for a fresh run if you want to keep the published measurements, or `--help` to change the seed, sizes or repeat count. See the [experiment report with tables and charts](report/member2_experiments.md).

## Member 2 racing

### Racing Screen

From the repository root, run `python main.py` with pygame-ce installed. Select **Quick Race** for the chosen circuit or **Start Championship** for the three-race series. Press Esc after a completed race or series to open the dashboard with those results. You can also launch the Racing Screen directly.

```bash
python -m gui.racing data/harbor_loop.json
python -m gui.racing --championship
```

Championship mode plays Lakeside Oval, Twin Peaks and Hairpin Drop in order. Each race defaults to two laps. Use Settings in the main menu or add `--laps 1` to the direct launch for a shorter demo. Press Enter between rounds to keep your score and move to the next circuit.

At each intersection the player chooses an outgoing road with the arrow keys and confirms with Enter. R buys the maximum legal amount at an active station, Space activates one nitro charge, W waits for a usable road or resource, Tab changes playback speed, and Esc exits. The game clock pauses while the player chooses a road. Opponents, event scheduling, pit stops and shared pickups use the same `GridRace` implementation as the headless CLI.

The right panel displays the championship top three by default. Press K to cycle through list sizes from one to four. At the start it shows points carried in from earlier rounds. As drivers reach checkpoints or receive results, it projects points from their positions. It confirms the points once every driver finishes or receives a DNF. DNFs receive zero points and there are zero bonus points.

The Racing Screen and dashboard use `championship.topk.top_k` and the shared championship comparator. Call `championship.record(round_number, grid)` on the race adapter after a completed race to get shared `RaceResult` rows. To repeat the heap comparison, run `python -m experiments.live_top_k --output-dir /tmp/racing-top-k`. [Member 2 report](report/member2_race_and_analytics.md)

### Four-racer headless races

Run from the repository root. The headless player follows the selected resource planner. Each entry in the standings includes its strategy, result, race time and remaining fuel.

```bash
python3 -m race data/harbor_loop.json --grid --trace
python3 -m race data/ridge_pass.json --grid --planner greedy --budget 10
python3 -m race data/orchard_run.json --grid --laps 3
python3 -m unittest tests.test_m2_grid tests.test_m2_planners -v
```

Harbor Loop, Ridge Pass and Orchard Run each have ten ordered checkpoints, a return road, four stations, three pickup branches, a dead-end spur, two designated shortcuts and additional cross-track connections. Their geometry, connections and travel costs differ. Each file opens directly in the Route Planner.

The four cars use one clock and one mutable track. At each timestamp the engine applies the entire event batch, resolves arrivals by racer ID (including who collects a shared pickup), then makes new departure decisions. Each departure keeps its entry conditions until arrival. Finishers rank by time and ID. Unfinished entries rank by completed laps, checkpoint progress, time and ID.

| Driver | Route and pit decisions |
|---|---|
| Player (headless) | Follows Navigator and resource advice, recalculated at decision vertices. The planner assumes unboosted travel. |
| Fixed route | Follows the authored main route. When a main road closes, uses its listed detour if available, otherwise applies waiting and recovery. |
| Shortcut | Takes the first open designated shortcut at its entrance, falling back to the main route when closed. |
| Minimum distance | Queries Navigator with the Distance preset to the next required checkpoint, Finish or Start. |

The opponents buy up to 40 units at the first available station reached on their route below 25% fuel. For the distance driver this is the nearest eligible station ahead along its chosen route. A racer stranded by fuel can use the shared emergency refuelling search. Opponents conserve nitro in this headless policy.

For replacement circuits, supply the normal graph JSON plus the `racing` object shown in the three files. `main` lists edge IDs in driving order for one simple cycle from Start through the checkpoints and Finish back to Start. `shortcuts` lists designated edge IDs in preference order, oriented from their authored entrance to their exit. A `detours` entry replaces one main edge with a directed sequence of legal roads that rejoins at the same endpoint. A `pickups` entry adds the pickup vertex ID and integer benefit to the same branch format. Branch interiors are distinct. The engine checks connectivity and checkpoint order when loading these routes.

### Resource planning

Pickup cost is the extra driving time of a branch under current road conditions, rounded up to whole seconds. Benefit is the circuit author's utility score. The player starts each lap with the CLI detour budget. Starting a chosen branch spends its quoted cost. Advice accounts for free nitro slots, active pickups, road closures and fuel feasibility. Predictions use the current track snapshot. Future events and other cars collecting pickups trigger new decisions. Trace lines marked `advice` show the selected pickup IDs, benefit, detour seconds, planned stop time and immediate purchase.

The 0/1 Knapsack table maximizes benefit and reconstructs item IDs. Unconstrained selection uses O(mB) time and space for m pickups and budget B. When inventory limits selection to k items it uses O(mB(k+1)). Greedy takes free positive-benefit pickups first and then sorts by descending benefit/cost, breaking ties by ID, in O(m log m) time. With the statement's budget of 10, greedy takes A for 30 while DP takes B+C for 48.

Refuelling DP starts at the racer's actual fuel and tracks the fewest paid stops per reachable fuel level along the fixed route. For each departure it tries skipping the purchase or buying the maximum legal amount. Every positive purchase costs the same five seconds and carrying extra fuel has no penalty, so a full legal purchase dominates a smaller positive purchase at that stop. Parent states reconstruct purchases in tenths of fuel. For L roads and capacity C tenths this takes O(LC) time and reconstruction space. Planning includes the following lap when available, since a car needs fuel after crossing Finish. An infeasible detour selection falls back to the baseline route and its fuel plan. The planner optimizes purchases on the supplied route.

The Algorithm Lab can step through `pickup_steps` and `refuel_steps` in `race/planner.py`. Gameplay runs those same generators to completion with emission disabled. The results include state counts.

### Single-racer demo

Run these commands from the repository root with Python 3.10 or newer. The race engine uses the standard library.

```bash
python3 -m race data/demo_race.json --boost-at-start --trace
python3 -m race data/demo_race.json --time-limit 2 --trace
python3 -m unittest discover -s tests -t . -p 'test_m2_*.py'
```

The small demo exercises all six event types. The first command completes two laps in 47.50 simulated seconds. The second reaches the deadline while waiting for the starting road to reopen. The larger `data/sample_circuit.json` demonstrates fuel exhaustion. Even its cheapest approach to checkpoint 4 from Start or a station requires at least 58.53 fuel, and the cheapest way out to Finish or a station costs another 58.53.

### Fuel and nitro

- Each racer starts with 100 fuel and one nitro charge. The tank holds 1,000 tenths (1,001 possible fuel levels including empty). Use `race.resources` for the planner's fuel arithmetic. The engine uses the graph's difficulty-adjusted consumption, applies any boost to the affected distance, then rounds the cost up to a tenth once per road.
- `race.move(edge_id)` checks direction, road status and fuel for the whole traversal before departure. It uses the entry conditions until arrival. A timeout mid-road charges only for distance covered and records the last reached vertex.
- `race.refuel(units)` buys up to 40 units once per visit to an active station, within the tank's free capacity. A positive purchase takes five simulated seconds. A sale accepted before an outage completes, and an interrupted stop delivers no fuel. The single-racer demo takes the maximum available purchase at each eligible station.
- `race.activate_nitro()` spends one charge for four seconds of up to 1.5× speed and 2× fuel per distance covered under boost. Boost time also elapses during waiting and pit stops. Speed caps apply during boost. Entering an active pickup adds one charge up to a maximum of three. A full racer leaves the pickup available.

### Events and recovery

Use a fresh Navigator per race and share `race.nav` with its consumers. A circuit JSON can contain an optional `events` array. Each entry supplies `at` (simulated seconds), `kind`, and `target` (edge or vertex ID). Optional `value` and `duration` fields configure the effect. The same fields work in `race.events.schedule(...)`, which returns a cancellable event ID.

| Priority | Kind | Value | Default lifetime |
|---|---|---|---|
| 1 | `road_blockage` | True blocks an edge. False clears a persistent blockage. | Until cleared |
| 2 | `shortcut` | True opens the gate. False closes it. A separate blockage still prevents entry. | Until reversed |
| 3 | `oil_spill` | Severity 1–4, default 2. Adds difficulty, an obstacle penalty of severity/4, and a travel-time factor of 1 + 0.1 × severity. | 20 s |
| 4 | `speed_restriction` | Travel-time factor above 1, default 1.5. A factor of 2 caps speed at half normal. | 15 s |
| 5 | `fuel_station` | False suspends service. True makes it available. | 30 s |
| 6 | `nitro_booster` | Activates one pickup at the target vertex. | Until collected or 25 s |

The counted min-heap orders entries by time, then priority, then insertion sequence. An expiry has its own sequence and removes its originating effect by ID. For concurrent road effects, the strongest difficulty penalty, obstacle penalty and speed cap apply independently over the baseline. Temporary blockages accumulate. The latest active availability or gate command controls its service or gate. Consuming a pickup clears its current stock, so old expiries cannot respawn it.

`cancel(id)` marks a pending activation in constant expected time. Its heap slot remains occupied until it reaches the top. Each heap push or pop takes O(log n). The Algorithm Lab can use `events.batches_until(time)` to step through the same batches as the engine and inspect `events.heap` for operation counts.

All events at a timestamp apply before a departure or an arrival pickup. Changes during movement or a paid stop cause the engine to reconsider the route at the next decision. It first tries the Navigator's preferred leg to the next required checkpoint, Finish or lap return. If fuel is insufficient, it searches for another affordable path including active stations. A stranded racer previews pending batches on a private copy of the track and queue, then waits only for a change that enables progress or for an unaffordable boost to expire. Waiting counts toward the race limit. Exhausted recovery and timeouts produce an explicit DNF. The trace records route choices, reroutes, waits, stops, arrivals and the result.

## Layout
    common/       counters.py (agreed counter format), heap.py (counted min-heap, shared),
                  steps.py (step-hook helper)
    graph/        graph.py (model + dynamic updates + JSON), cost.py (cost, presets, A* ratio),
                  traversal.py (BFS, DFS, components, dead ends, alternative routes),
                  routing.py (Dijkstra, A*, planRoute, comparePresets), navigator.py (facade)
    data/         sample_circuit.json (10 checkpoints, 2 shortcuts, cycle, dead end,
                  2 fuel stations, nitro, one-way road), demo_presets.json (4 presets -> 4 routes)
    report/       screenshots/ (tests passing + Route Planner runs, for the report's testing section),
                  member1_sections.md (Member 1 report text: 4.1, Acts 1-2, Exp 1-2, Challenge 2)
    gui/          planner_state.py (screen logic, no pygame), route_planner.py (pygame screen)
    experiments/  graphgen.py, exp1_bfs_dfs.py, exp2_dijkstra_astar.py, challenge2_presets.py,
                  results/ (raw + summary CSVs and charts for Exp 1, Exp 2, Challenge 2)
    tests/        test_m1_*.py (+ m1_helpers.py with independent reference algorithms)

## API for teammates
    from graph import loadGraph, Navigator
    g   = loadGraph("data/sample_circuit.json")     # path, dict, or JSON string
    nav = Navigator(g)                              # one per circuit

    # routing (RouteResult: found, vertices, edges, cost, distance, time, fuel, counters, legs, failed_leg)
    nav.shortestPath(src, dst, preset="Balanced", algorithm="dijkstra"|"astar")
    nav.planRoute(racer, preset=None, algorithm="dijkstra")   # racer: current_vertex/currentVertex,
                                                               #        next_checkpoint/nextCheckpoint (order number)
    nav.planRouteFrom(current_vertex, next_checkpoint=1, preset=None)
    nav.comparePresets(src, dst)     nav.compareRoutes([edge_ids, ...], preset)

    # live graph updates - no rebuild; every later search uses the new state
    nav.blockEdge(id)  nav.unblockEdge(id)  nav.setRestricted(id, time_factor)
    nav.setEdgeEffects(id, time_factor=1.0, extra_difficulty=0, obstacle_penalty=0.0)  # ABSOLUTE final values
    nav.setVertexActive(id, bool)                    # FuelStation / NitroPickup only

    # exploration
    nav.bfs(src, dst=None)  nav.dfs(src=None)  nav.components()  nav.hasCycle()
    nav.deadEnds()  nav.reachability(src)  nav.alternativeRoutes(src, dst, main_edges, max_routes=10, ...)

    # Algorithm Lab: the SAME code as gameplay, emitting one dict per step
    for step in nav.bfsSteps(src, dst): ...     # also dfsSteps, dijkstraSteps, astarSteps, planRouteSteps
    # the generator's return value (StopIteration.value) is the final result

Step dict ops - BFS/DFS: discover, expand/finish, examine, cycle.  Dijkstra/A*: push, expand,
examine, relax.  planRoute: all of those + leg_done.

Counters (dict): expanded, relaxed, heapOps, visited, examinedEdges, reopened, pathCost, timeMs.

## Route Planner screen (gui/route_planner.py)
Class `RoutePlannerScreen(nav)` with `handle_event(event) -> "back" | None` and `draw(surface)`, so
Member 3's menu can embed it in its own loop (`.run()` is the standalone loop).  Left-click start then
destination; 1-4 presets; A Dijkstra/A*; TAB cycles candidates; right-click a road closes/reopens it
and the route is recalculated at once; R reachable checkpoints (BFS); L full-lap plan; X reopen all.
Candidates shown with distance, time, fuel, the exact scalar cost and counters: optimal route
(Dijkstra/A*), fewest-roads route (BFS) and the best 3 alternatives (bounded DFS enumeration).

## Rules / definitions to state in the report
* Edge cost = w_d*D + w_t*T + w_f*F + w_r*R + w_o*O, each term normalised:
  D=dist/maxDist, T=effTime/maxBaseTime, F=effFuel/(maxFuelCost*1.4), R=(effDifficulty-1)/4,
  O=obstaclePenalty (0..1 scale).  Reference maxima are static (computed from base edge data).
  Presets (w_d,w_t,w_f,w_r,w_o): Balanced .25/.25/.20/.15/.15, Speed .20/.60/.05/.05/.10,
  Economy .20/.10/.55/.05/.10, Safety .05/.10/.05/.40/.40.  "Distance" (1,0,0,0,0) is internal
  (Opponent 3).  The displayed cost IS the optimised cost (CostModel.edge_cost).
* Effective values: time = baseTime*timeFactor; difficulty = min(5, difficulty+extra);
  fuel = fuelCost*(1+0.1*(effDifficulty-1)).  Modifiers can only worsen an edge.
* Blocked edges are skipped; Restricted edges stay traversable at their worse effective cost.
  An inactive service vertex can still be driven through; only its service is unavailable.
* Counters: relaxed = improving relaxations; examinedEdges = all edges looked at.
* A*: h = ratio*euclid, ratio = min(baseCost(e)/euclid(e)); admissible AND consistent (so no
  reopening); ratio 0 -> h=0.  Reopening is still supported for custom heuristics.
* Dead end = non-mandatory vertex that cannot reach the finish without reversing: a vertex with
  no directed path to the finish, or in a pendant branch (leaf peeling).  Spurs ending in a
  mandatory checkpoint are not dead ends.
* Alternative route = simple path differing from the main route by >= 1 edge; limits:
  max_routes (10), max_edges (V-1), max_expansions (200 000); pruned to vertices that reach dst.
* planRoute plans ONE lap: current vertex -> checkpoint k -> ... -> last checkpoint -> Finish.
  If a leg is unreachable: found=False, failed_leg=(from,to) -> Member 2 applies the recovery rule.
  Call it again from the racer's current vertex after each batch of same-time events.

---

# Member 3 (Architect): track generation, ranking, championship, menu, dashboard, Lab

Start the whole game from the repository root (Windows: `py` instead of `python`):

    python main.py                                                      # Main Menu (needs pygame-ce)

## Run
    python -m unittest discover -s tests -t . -p "test_m3_*.py" -v     # 57 Member 3 tests
    python -m unittest discover -s tests -t . -p "test_*.py"            # every test
    python -m trackgen.circuits                                         # regenerate + validate data/circuit_*.json
    python -m experiments.exp5_sorting_topk                             # Experiment 5 (add --quick for a smoke run)
    python -m experiments.challenge1_trackgen                           # Challenge 1 (+ rejected candidates)
    python -m gui.menu                                                  # same as main.py

## Layout (Member 3)
    championship/ comparator.py (THE total order of Section 4.6, counted), scoring.py (points table,
                  RaceResult / ChampionshipEntry / Season, classification), sorting.py (Merge, Quick,
                  Heap Sort + Lab step generators), topk.py (size-k heap, heapify+k pops)
    trackgen/     mst.py (Kruskal + union-find), backtracking.py (generic solver with pruning
                  counters), geometry.py (crossings, Tarjan bridges), generator.py (MST backbone ->
                  lap -> shortcuts -> backtracking placement -> validate, retry limit 25),
                  validator.py (playability checks via Member 1's Navigator), circuits.py (3 circuits)
    data/         circuit_1_lakeside_oval.json, circuit_2_twin_peaks.json, circuit_3_hairpin_drop.json
    gui/          menu.py (Main Menu), dashboard.py + dashboard_state.py, algorithm_lab.py +
                  lab_state.py, ui.py (shared drawing helpers)
    experiments/  exp5_sorting_topk.py, challenge1_trackgen.py (results in experiments/results/)
    report/       member3_sections.md
    tests/        test_m3_ranking.py, test_m3_trackgen.py, test_m3_screens.py

## Circuit files (data/circuit_*.json)
Same format as `sample_circuit.json` (loadGraph validates it) plus three optional keys:
`name`; `racing` (main lap edge ids in driving order, shortcut ids, one detour branch, two nitro
pickup branches, the format the race engine's RacingLines reads); `events` (4 scripted events in
the race engine's `EventQueue.schedule` format); `generator` (seed, attempt and backtracking
statistics). Each circuit: 37 vertices, 42-44 roads, 10 ordered checkpoints, 2 one-way shortcuts,
4-6 fuel stations on the lap, 2 nitro pickups, a dead-end spur, 3 obstacle roads, one-way detour
roads, and several cycles. All pass every validator check.

## API for teammates
    from championship import Comparator, rank, top_k, Season, classify, from_round_rows
    rank(entries, "merge" | "quick" | "heap")      # SortResult (list) + .stats (comparisons, ms)
    top_k(entries, k)                              # size-k heap, identical to rank(entries)[:k]
    from_round_rows(rows)                          # race engine RoundResult rows -> RaceResult
    Season().record(race_id, results); Season().entries()   # standings rows to rank

    from trackgen.validator import validate        # validate(path | dict).ok / .summary() / .table()
    from trackgen.generator import CircuitSpec, generate

## Rules frozen by Member 3
* Points 25 18 15 12 10 8 6 4 2 1 (places 1-10), DNF / unfinished = 0 points but still classified
  (after finishers, by laps, checkpoints, elapsed time, racer ID). No bonus points
  (`FASTEST_LAP_BONUS = 0`; if enabled it goes to the fastest finisher).
* Comparator: more points, more wins, lower position sum, lower best fastest lap (none = worst),
  lower racer ID. Used by all three sorts, top-k and the dashboard.
* Quick Sort pivot: middle element, Dijkstra three-way partition, smaller side first.
