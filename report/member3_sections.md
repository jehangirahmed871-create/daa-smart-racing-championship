# Member 3 (Architect) report sections

These are Member 3's parts of the technical report: Sections 1-3 (title page, introduction,
architecture and game flow), Section 4.6 (scoring and the common comparator), Act 4 (MST
backbone, backtracking placement, validator), Act 5 (sorting and top-k), the Member 3
integration points and tests, Experiment 5, Advanced Challenge 1, and Sections 9-10
(limitations, challenges, future work, conclusion, references). Member 3 compiles the final
PDF from this file, `member1_sections.md` and Member 2's sections. Every number below comes
from `experiments/results/` and can be regenerated with the commands in the README.

---

## 1. Title page

**Smart Racing Championship: The Algorithmic Racing Challenge**
Design and Analysis of Algorithms, Fall 2026, Section SE-C

| Member | Role | Registration no. |
|---|---|---|
| Jehangir Ahmed | Member 1, Navigator (graph model and routing) | 24I-3143 |
| Ahmed Tanweer | Member 2, Strategist (race engine, resources, events) | 23I-3019 |
| Abdul Wadood | Member 3, Architect (track generation, ranking, championship) | 24I-3055 |

Submission: `24I-3143_23I-3019_24I-3055_SE-C.zip`, 05 December 2026.

---

## 2. Introduction and problem statement

Smart Racing Championship is a 2D top-down racing game in which every game decision is made
by a classical algorithm. A circuit is a road network: intersections, ten ordered checkpoints,
Start and Finish, fuel stations, nitro pickups, obstacles, shortcuts and one-way roads. The
player and three deterministic computer opponents drive two laps. They must visit the
checkpoints in order, manage limited fuel and nitro, and react to road closures and other
events. After each race, points are awarded and the championship standings are updated.

The project is an algorithms project, not a graphics project. The problem is to model the game
as data structures (an adjacency-list graph with a scalar edge cost, records for racers,
results and events) and to solve each sub-problem with an algorithm whose correctness and
complexity we can argue and measure:

| Sub-problem | Algorithm(s) | Owner |
|---|---|---|
| explore a circuit, find reachable checkpoints, cycles, dead ends | BFS, DFS | Member 1 |
| best route under a weighted cost, in checkpoint order | Dijkstra, A* | Member 1 |
| which pickups to take, where to refuel | 0/1 Knapsack DP, refuelling DP, greedy | Member 2 |
| run race events in a deterministic order | binary min-heap priority queue | Member 2 |
| build a new playable circuit | Kruskal MST + backtracking + validator | Member 3 |
| rank the championship | Merge Sort, Quick Sort, Heap Sort, size-k heap top-k | Member 3 |

No machine learning is used. Opponents follow fixed rules, so the same track, event script
and start state always give the same race.

---

## 3. System architecture and game flow

### 3.1 Modules

The code is plain Python 3.10+ (standard library only). pygame-ce draws the screens and
matplotlib draws the experiment charts. Both are optional for the algorithms and the tests.

```
main.py ─> gui/menu.py  (Main Menu, owns the window and the loop)
             ├─ gui/route_planner.py     Track Explorer / Route Planner   (Member 1)
             ├─ gui/racing.py            Racing Screen                    (Member 2)
             ├─ gui/algorithm_lab.py     Algorithm Lab                    (Member 3)
             └─ gui/dashboard.py         Championship Dashboard           (Member 3)

graph/         Graph, Edge, Vertex, CostModel, BFS, DFS, Dijkstra, A*,
               planRoute, Navigator facade                                (Member 1)
race/          rules, race engine, opponents, Knapsack/refuel DP, greedy,
               event min-heap, GridRace (4 racers)                         (Member 2)
championship/  comparator, scoring, Merge/Quick/Heap Sort, top-k           (Member 3)
trackgen/      Kruskal MST, backtracking solver, generator, validator,
               the 3 circuit files                                         (Member 3)
common/        counted MinHeap, Counters, step-hook helper                 (shared)
data/          circuit JSON files
experiments/   Experiments 1-5 and the challenges, raw CSVs and charts
tests/         unittest suites per member
```

Dependencies point one way. The screens call the algorithm packages, and the algorithm
packages never import a screen. `graph` has no dependencies on other members' code. `race`
and `trackgen` use `graph` through the `Navigator` facade, and `championship` depends only on
`common`. Each module can therefore be tested on its own, without a window.

### 3.2 Shared contracts

* **Circuit JSON.** `vertices` and `edges` use exactly the field names of Section 3.1, and
  `loadGraph()` validates them. Optional keys: `racing` (the authored main lap, shortcuts,
  detour and pickup branches used by the deterministic opponents), `events` (scripted race
  events) and `name`.
* **Navigator.** One object per circuit for routing, graph updates and step hooks. The race
  engine, the Route Planner, the validator and the Lab all use it.
* **Step hooks.** Every algorithm is written once, as a generator that yields one dict per
  step when `emit=True`. Gameplay runs the same generator to completion with `emit=False`,
  so no step objects are built. The Algorithm Lab iterates it with `emit=True`. This is how
  the Lab uses the same implementation as gameplay (Section 1, design principle).
* **Counters.** Graph searches report `expanded, relaxed, heapOps, visited, examinedEdges,
  reopened, pathCost, timeMs`. Sorts report `comparisons` and `timeMs`.
* **Comparator.** One total order (Section 4.6) used by every sort, top-k, the dashboard and
  the Racing Screen's live standings.

### 3.3 Game flow

1. **Main Menu** (`python main.py`). Choose Start Championship, Quick Race, Track Explorer,
   Algorithm Lab, Championship Dashboard, Instructions or Settings. LEFT and RIGHT select the
   circuit, and Settings sets laps (1-3) and the dashboard's sort method.
2. **Track Explorer** (Member 1). Inspect the graph, reachable checkpoints, alternative routes
   and route costs under the four presets. Close roads and watch the route recalculate.
3. **Race** (Member 2). Four racers start at Start with a full tank. The event heap fires
   scheduled closures and restrictions, the graph is updated in place, and routes are
   recalculated from each racer's current vertex. A lap counts after checkpoints 1..10 in
   order and Finish.
4. **Results.** When the race ends, the menu takes the classified results from the Racing
   Screen (`championship.rounds`), re-derives the points from the frozen table and records
   them in the season.
5. **Dashboard.** The standings are ranked with the common comparator (Merge Sort by
   default, Quick or Heap Sort on request; all three are run and checked to agree), and the
   top-k panel uses the size-k heap.
6. In championship mode the three circuits run in order (Lakeside Oval, Twin Peaks, Hairpin
   Drop). The champion is the leader after the last race.

The **Algorithm Lab** can be opened at any time. It steps through BFS, DFS, Dijkstra, A*,
the checkpoint lap plan, Knapsack DP, greedy, refuelling DP, the event heap, Kruskal, the
track generator, the three sorts and top-k on the selected circuit, showing the counters and
a step log.

---

## 4.6 Championship scoring and the common comparator (`championship/`)

**Frozen rules** (fixed before testing, `championship/scoring.py`):

* Points for places 1-10: 25, 18, 15, 12, 10, 8, 6, 4, 2, 1. Places 11 and lower score 0.
* Finishers are ordered by finish time, and exact ties by lower racer ID.
* Racers who did not finish (DNF, or still running at the time limit) are classified after
  every finisher by laps completed, then checkpoints completed, then elapsed time, then racer
  ID. They score **0 points**, but their classified position still counts in the
  "sum of finishing positions" tie-breaker.
* **No bonus points** (`FASTEST_LAP_BONUS = 0`), the same as the Racing Screen. The code
  supports a fastest-lap bonus for the fastest finisher, but it is switched off.
* A win means classified first and finished.

**Records.** `RaceResult(raceId, racerId, finishPosition, finishTime, fastestLap,
bonusPoints, pointsAwarded, status)` and `ChampionshipEntry(racerId, totalPoints, wins,
sumOfFinishPositions, bestFastestLap)` follow Section 3.2. `Season.entries()` folds all
recorded races into one entry per racer in O(total results).

**Comparator** (`championship/comparator.py`). Entry *a* ranks ahead of *b* when, in this
order, it has (1) more points, (2) more wins, (3) a lower sum of finishing positions, (4) a
lower best fastest lap (no lap yet counts as +∞), or (5) a lower racer ID.

```
compare(a, b):                       # < 0  means a ranks ahead of b
    for (field, better) in [(points, larger), (wins, larger), (posSum, smaller),
                            (bestLap, smaller), (racerId, smaller)]:
        if a.field != b.field: return -1 if a.field is better else +1
    return 0                         # only when a and b are the same racer
```

Racer IDs are unique, so the order is **total**: `compare` returns 0 only for the same racer.
Every correct sort must therefore produce exactly the same ranking, which our tests check.
The `Comparator` class counts comparisons, the number of fields inspected, and how many
comparisons were decided by the racer-ID rule.

---

## Act 4: Dynamic track, MST and backtracking (`trackgen/`)

Member 2 covers the event heap part of Act 4. This part covers how circuits are built and
validated.

### Generation pipeline (`trackgen/generator.py`)

```
generate(spec):
  for attempt in 0 .. 24:                                   # documented retry limit
     rng   = Random(spec.seed * 1000 + attempt)             # deterministic
     P     = place ring points on a closed curve (oval / peanut / teardrop)
             + satellite points off the ring, min spacing 42
     C     = k-nearest-neighbour pairs (k = 4), kept only if they cross no shorter pair
     if C is disconnected: reject("spanning forest, not a tree")
     T     = Kruskal(P, C)                                  # MST backbone, weight = length
     lap   = longest fundamental cycle of T                 # add the non-tree road whose
                                                            # tree path is longest
     if |lap| < 20: reject("lap too short")
     add 2 shortcut chords across the lap (one-way, shorter, harder)
     add up to 2 extra non-tree roads (new cycles = alternative routes)
     A     = backtrack(stations, checkpoints 1..10, Finish on the lap)   # stage A
     B     = backtrack(2 nitro branches, 1 detour branch, dead end,
                       3 obstacle roads)                                # stage B
     set distance >= straight line, time, fuel, difficulty; branch roads of the detour one-way
     if validate(track) fails: reject(report)
     return track
```

**Why an MST backbone, and why it is not enough.** The MST connects every point with the
least total road length and no cycles, so it is a cheap, connected skeleton. A tree has no
laps and no alternative routes, so we add extra roads. The closing road of the longest
fundamental cycle turns the longest tree path into the main lap. Shortcut chords and extra
candidate roads add the cycles the game needs. One-way roads (the two shortcuts and the
detour branch) are added only **after** the MST, because the MST is undirected by definition.
The validator then checks reachability in the resulting directed graph.

### Kruskal (`trackgen/mst.py`)

```
Kruskal(V, C):
    sort C by (weight, min endpoint, max endpoint)          # deterministic ties
    UF = make-set(v) for v in V
    T = []
    for (u, v, w) in C:
        if find(u) != find(v):  union(u, v); T.append((u, v, w))
        if |T| = |V| - 1: break
    return T, components = number of UF sets
```

*Correctness.* This is the cut property. When (u, v) is accepted, it is the lightest
candidate crossing the cut between u's component and the rest, so some MST contains it. A
rejected candidate would close a cycle, and it is the heaviest edge on that cycle. If the
candidate graph is disconnected, the loop ends with c > 1 sets and V − c edges, which is a
minimum spanning **forest**. `MSTResult.is_tree` reports this, and the generator rejects such
candidates instead of treating a forest as a tree (test
`test_disconnected_gives_spanning_forest_not_tree`; Challenge 1, case a).

*Complexity.* Sorting takes O(E log E). Union-find with path compression and union by rank
costs O(α(V)) per operation, so the total is O(E log E). The candidate graph has E ≤ kV,
so this is O(V log V) here. Finding the longest fundamental cycle costs O(V) per non-tree
road (one tree BFS each), O(EV) in total, which is about 70 × 37 operations for our circuits.

### Backtracking placement (`trackgen/backtracking.py`)

A generic depth-first solver. Variables are assigned in a fixed order. Each candidate value is
checked by the pruning rules **before** its subtree is explored. The solver uses an explicit
stack, so it has no recursion limit, and a node limit (60 000) so it can never freeze.

```
solve(vars, domain, check, goal):
    assign(i): if i = |vars|: return goal(assignment) ok
               for x in domain(vars[i], assignment):
                   if (rule := check(vars[i], x, assignment)) is not None:
                       prunes[rule] += 1; continue           # prune this subtree
                   assignment[vars[i]] = x
                   if assign(i + 1): return true
                   delete assignment[vars[i]]                # backtrack
               return false
```

**Stage A** places fuel stations, then checkpoints 1..10, then Finish, on lap positions
1..L−1 (Start is position 0). Stations go first: their constraint depends only on other
stations, so placing them first stops the solver from retrying every checkpoint layout for a
station layout that can never work. A first version placed checkpoints first and reached the
node limit on most attempts. **Stage B** places two nitro-pickup branches (a lap road a→b
replaced by a→pickup→b), one detour branch, a dead-end tip (a leaf satellite) and three
obstacle roads.

| Pruning rule | What it prunes | Why it is safe |
|---|---|---|
| capacity | a checkpoint position leaving fewer free lap positions than the checkpoints still to place (+ Finish) | no completion of that prefix exists |
| order | a position not after the previous checkpoint | checkpoint order must follow the lap |
| shortcut-interior | a checkpoint, Finish or station inside a shortcut's span | the shortcut would skip it, which is illegal |
| occupied | a checkpoint on a station's position | one role per vertex |
| checkpoint-spacing | consecutive checkpoints closer than 45 units | spreads checkpoints round the lap; a closer pair is never needed |
| max-degree | checkpoints on vertices of degree > 4; new roads that would raise any vertex above 4 | keeps junctions readable; other positions remain |
| station-spacing | stations < 3 lap roads apart, or > 22 fuel units of lap between consecutive stations (including the wrap-around) | guarantees a feasible fuel plan exists, and the validator re-checks it |
| branch-distinct | two branches sharing a satellite or a main road | branches must be disjoint for the opponents' route format |
| pickup-spacing | nitro branches < 4 lap roads apart | spreads pickups |
| crossing | a new road crossing an existing road | keeps the road network planar |
| bridge | an obstacle on a bridge road (Tarjan's low-link DFS, O(V+E)) | a closure or obstacle there would cut the track in two |
| obstacle-spacing | obstacle roads < 3 hops apart | avoids impassable clusters |

*Worst case.* With d candidate values for each of n variables, the search tree has up to
O(dⁿ) nodes. Stage A has about 15 variables and about 28 positions each, so blind search is
hopeless. Pruning is what makes it work: the three circuits needed only 245, 92 and 66
stage-A nodes (`ch1_circuits.csv`). The node limit and the 25-attempt retry limit bound the
work even when no solution exists.

### Validator (`trackgen/validator.py`)

A connected graph is not automatically playable. `validate()` runs every check and records
pass or fail with a reason. It never stops at the first failure, so a rejection always says
why. All reachability work calls Member 1's Navigator: `bfs`, `planRouteFrom`,
`shortestPath`, `deadEnds`, `alternativeRoutes` and `hasCycle`.

| Check | Rule |
|---|---|
| format | `loadGraph` succeeds; one Start, one Finish; checkpoint orders exactly 1..k |
| minimum-content | ≥ 10 checkpoints, ≥ 2 shortcuts, a cycle, a dead end, ≥ 1 fuel station, ≥ 1 nitro pickup |
| all-reachable | every vertex reachable from Start (directed BFS) |
| ordered-checkpoints | Start → cp1 → … → cp10 → Finish exists in the **directed** graph (planRoute legs) |
| lap-return | Finish → Start exists, so laps can repeat |
| no-trap | no vertex that can never reach Finish (directed) |
| two-routes | some leg of the planned lap has an alternative route, so there are ≥ 2 distinct ordered lap routes |
| fuel-plan | two laps are feasible with tank 100 and ≤ 40 units per stop: fill up at every active station along the racing line or the Economy/Balanced lap plan. Filling to the maximum is optimal for feasibility, so if it fails, no purchase plan succeeds |
| racing-lines | the authored main lap is a simple directed lap Start → checkpoints in order → Finish → Start, and the shortcuts are designated shortcut roads |
| event-targets | every scripted event targets an existing road or vertex of the right kind, and every road closure still leaves the lap completable |

All three circuits pass all 10 checks. Their main properties:

| Circuit | Shape | Vertices | Roads | Lap vertices | Fuel stations | MST weight | Stage A nodes / backtracks | Stage B nodes |
|---|---|---|---|---|---|---|---|---|
| Lakeside Oval | oval | 37 | 44 | 29 | 5 | 2238.3 | 245 / 26 | 13 |
| Twin Peaks | peanut | 37 | 44 | 30 | 6 | 2510.5 | 92 / 1 | 10 |
| Hairpin Drop | teardrop | 37 | 42 | 27 | 4 | 1983.9 | 66 / 7 | 17 |

Each circuit also has 2 one-way shortcuts, 2 nitro pickups, a one-way detour, 3 obstacle
roads, a dead-end spur, and 4 scripted events (shortcut closure, road blockage, speed
restriction, oil spill). The topologies differ (different degree sequences, tested). All four
racers of the race engine finish two laps on each circuit.

---

## Act 5: Championship ranking (`championship/sorting.py`, `championship/topk.py`)

All three sorts take the same counted `Comparator`, return a new list (the input is never
mutated), and are written as step generators for the Lab.

### Merge Sort (primary ranking)

```
mergesort(a, lo, hi):                 # sorts a[lo:hi]
    if hi - lo <= 1: return
    mid = (lo + hi) / 2
    mergesort(a, lo, mid); mergesort(a, mid, hi)
    i, j = lo, mid
    while i < mid and j < hi:
        if compare(a[j], a[i]) < 0: take a[j]   # right strictly ahead
        else:                       take a[i]   # left first on ties -> stable
    copy the rest; write the buffer back to a[lo:hi]
```

*Correctness.* By induction on the length: both halves are sorted, and the merge always
outputs the leading remaining element. Taking the left element on ties makes it stable.
*Complexity.* Θ(n log n) comparisons in every case (at most n⌈log n⌉), with one auxiliary
buffer of size n, O(n) extra space. The recursion depth is only log₂ n.

### Quick Sort (alternative ranking)

The pivot is the **middle element** (index (lo+hi)/2), swapped to `lo`. Dijkstra's three-way
partition then splits the range into < pivot, = pivot and > pivot. An explicit stack holds the
ranges, and the **smaller** side is processed first, so the stack holds O(log n) ranges.

```
partition3(a, lo, hi, pv):      lt = lo, i = lo + 1, gt = hi
    while i <= gt:
        c = compare(a[i], pv)
        if c < 0: swap(a[lt], a[i]); lt++, i++
        elif c > 0: swap(a[i], a[gt]); gt--
        else: i++
    # a[lo:lt] < pv,  a[lt:gt+1] == pv,  a[gt+1:hi+1] > pv
```

*Correctness.* The invariant in the comment holds after every iteration, and recursing on the
two outer parts sorts the range. *Complexity.* O(n log n) on average and O(n²) in the worst
case (when every pivot is extreme). O(log n) stack space with smaller-side-first, and not
stable (stability does not matter under a total order). *Pivot choice.* Standings are often
already nearly in order (the previous race's ranking), and the middle element splits sorted
and reverse-sorted input evenly. Experiment 5 measures two alternatives. "First element"
costs exactly n(n−1)/2 comparisons on reverse-sorted input. Median-of-three works on random
input, but the three-way partition's swaps toward the end turn sorted input into runs that
defeat it. *Three-way partition and duplicates.* Under our total order only the pivot itself
compares equal, so three-way partitioning behaves like two-way on standings. It keeps the
method robust for any key with real duplicates.

### Heap Sort (third ranking)

The array is built into a heap whose root is the entry that ranks **last**, using Floyd's
bottom-up heapify (O(n)). Then n−1 times the root is swapped to the end and sifted down
(O(log n) each), which leaves the array in ranking order (leader first). Θ(n log n), in place,
O(1) extra space, not stable.

### Top-k with a priority queue

```
topk(entries, k):                     # size-k heap, root = weakest of the kept leaders
    H = empty min-heap ordered by "ranks later"
    for e in entries:
        if |H| < k:                     push(H, e)
        elif compare(e, peek(H)) < 0:   pop(H); push(H, e)   # e beats the weakest leader
    return pop all of H, reversed       # leader first
```

O(n log k) time and O(k) extra space. It uses the shared counted `MinHeap` (common/heap.py),
the same heap class as Dijkstra and the event queue. That is the "supporting data structure"
the spec asks us to distinguish: the heap is a data structure, and top-k and Heap Sort are
algorithms built on it. The alternative `top_k_heapify` builds a heap of all n entries
(O(n)) and pops k times, O(n + k log n). Tests check that both equal the first k entries of
the full sort for every k from 0 to n+, including a racer-ID tie-break case.

---

## Integration points (where Member 3 code runs in the game)

| Caller | Call | Purpose |
|---|---|---|
| Main Menu (`gui/menu.py`) | `trackgen.circuits.CIRCUIT_FILES`, `loadGraph`, `Navigator` | load the three championship circuits for every screen |
| Main Menu, after a race | `from_round_rows(screen.championship.rounds[...])`, `Season.record` | turn the Racing Screen's classification into RaceResults with points from the frozen table |
| Championship Dashboard | `Season.entries`, `rank(entries, method)` (all 3 sorts), `top_k` | standings, agreement check, top-k panel and comparison counts |
| Race engine / Racing Screen (Member 2) | the circuit files' `racing` and `events` objects; comparator and `top_k` for live standings | deterministic opponents' lines, scripted events, Challenge 3 |
| Algorithm Lab | `graph_mst_steps`, `generate_steps`, `merge/quick/heap_sort_steps`, `top_k_steps` (+ Member 1 and 2 hooks) | step-by-step view of the same functions |
| Validator → Member 1 | `bfs`, `planRouteFrom`, `shortestPath`, `deadEnds`, `alternativeRoutes`, `hasCycle` | reachability without re-implementing it |

---

## Testing (Member 3)

`python -m unittest discover -s tests -t . -p "test_m3_*.py" -v` runs **58 tests, all
passing**. The whole suite (`-p "test_*.py"`) runs 191 tests on the merged `main`, all passing
(Member 1's 78, Member 2's 55 and Member 3's 58).

| Spec 9.1 item | Test(s) |
|---|---|
| sorting: empty / singleton | `test_empty_and_singleton` |
| random, sorted, reverse-sorted, duplicate-heavy | `test_random_sorted_reverse_duplicates` (5 sort variants each) |
| all methods agree, same comparator | `check_all` in every sorting test; `test_matches_ranking_key_on_all_pairs` |
| racer-ID tie-breaker case | `test_all_equal_except_id_needs_tie_break`, `test_racer_id_tie_break_in_top_k` |
| top-k = first k of full sort | `test_equals_prefix_of_full_sort` (k = 0 … n+), `test_steps` |
| Quick Sort worst case | `test_quick_first_pivot_worst_case_is_quadratic` (exactly n(n−1)/2) |
| championship standings after multiple races | `test_standings_after_multiple_races`, `test_synthetic_season` |
| scoring rules, DNF, time ties | `test_points_table`, `test_classify_finish_time_then_id_then_unfinished_rules` |
| MST correct | `test_classic_example`, `test_matches_brute_force_on_small_graph` |
| disconnected candidate → spanning forest | `test_disconnected_gives_spanning_forest_not_tree`, `test_disconnected_candidates_are_rejected` |
| valid tracks pass, invalid rejected | `test_three_circuit_files_exist_and_are_valid`, `test_rejects_unreachable_checkpoint`, `test_rejects_wrong_one_way_direction`, `test_rejects_when_no_fuel_stations`, `test_rejects_sample_circuit_fuel` |
| backtracking finds / proves none / stops at limit | `test_n_queens_and_pruning_counts`, `test_no_solution_and_node_limit` |
| generator deterministic, files reproducible | `test_deterministic`, `test_files_match_generator` |
| Lab uses gameplay code | `test_lab_uses_the_gameplay_result` (Lab Dijkstra = `shortestPath`), `test_does_not_change_the_live_graph` |
| screens open and return | `test_menu_opens_every_screen_and_returns`, `test_every_available_algorithm_runs_to_the_end` |

Independent oracles: Python's `sorted(key=ranking_key)` for every sort, and brute force over
all 4-edge subsets for Kruskal.

Screenshots (`report/screenshots/`): 07 Main Menu, 08 Lab track generator mid-backtracking,
09 Lab A* with counters, 10 Lab Knapsack DP (Member 2's code), 11 Dashboard after three
headless engine races, 12 Dashboard with the 10-racer season and the racer-ID tie-break.
They were taken on a local test merge of `main` with Member 2's `member2` branch, so that
the race engine is present.

---

## Experiment 5: Sorting and top-k

**Objective.** Compare Merge, Quick and Heap Sort on standings of growing size in four input
orders, and compare top-k retrieval with a size-k heap against full sorting, all with the
common comparator.

**Environment.** Windows 11, CPython 3.14.7, Intel x86-64 (Family 6 Model 78), the same
machine and session for every method (`exp5_environment.csv`).

**Input.** `ChampionshipEntry` records from a seeded RNG (`make_entries`). n ∈ {100, 500,
1 000, 2 000, 5 000, 10 000}, in four orders:
*random*; *sorted* (already in ranking order); *reverse*; and *duplicates* (only two values
per field, so large groups are equal on points, wins, position sum and best lap, and only the
racer ID separates them).

**Procedure.** Every method sorts the same instance. Correctness is checked once per
instance, outside the timed runs: every output must equal `sorted(key=ranking_key)`. Then 1
warm-up run and 5 timed runs, with garbage collection before each. The time covers the call,
including copying the input list (data-structure initialisation), and excludes input
generation. The comparison count is deterministic. Quick Sort also ran with the
`median3` and `first` pivot rules. `first` was skipped on sorted and reverse input above
n = 2 000, because it is quadratic there.

**Results: comparisons and mean time** (`exp5_summary.csv`, raw runs `exp5_raw.csv`, chart
`exp5_sorting.png`). The last column is comparisons / (n log₂ n).

| n | order | Merge cmp / ms | Quick (middle) cmp / ms | Heap cmp / ms |
|---|---|---|---|---|
| 1 000 | random | 8 696 / 10.0 | 11 788 / 11.0 | 16 873 / 19.8 |
| 1 000 | sorted | 4 932 / 7.6 | 8 895 / 12.6 | 17 583 / 18.0 |
| 1 000 | reverse | 5 044 / 7.1 | 8 704 / 10.3 | 15 965 / 14.9 |
| 1 000 | duplicates | 8 739 / 12.1 | 10 619 / 12.7 | 16 870 / 18.6 |
| 10 000 | random | 120 382 / 138.4 | 159 763 / 152.8 | 235 355 / 228.4 |
| 10 000 | sorted | 64 608 / 79.3 | 122 147 / 125.8 | 244 460 / 243.2 |
| 10 000 | reverse | 69 008 / 91.0 | 122 010 / 131.5 | 226 682 / 246.9 |
| 10 000 | duplicates | 120 406 / 156.4 | 156 531 / 216.3 | 235 337 / 290.1 |

Comparisons / (n log₂ n) at n = 10 000: Merge 0.49-0.91, Quick (middle) 0.92-1.20, Heap
1.71-1.84. The pivot-rule study is in the same file:

| n | order | Quick median3 | Quick first |
|---|---|---|---|
| 1 000 | random | 10 565 | 11 137 |
| 1 000 | sorted | 24 947 (2.5 n log n) | 35 456 |
| 1 000 | reverse | 19 595 | **499 500 = n(n−1)/2**, 523 ms |
| 10 000 | sorted | 734 829 (5.5 n log n) | not run |

**Top-k** (n = 5 000 random, `exp5_topk_summary.csv`, chart `exp5_topk.png`):

| k | size-k heap cmp / ms | heapify + k pops cmp / ms | full Merge Sort cmp / ms |
|---|---|---|---|
| 1 | 4 999 / 5.5 | 9 422 / 11.4 | 55 247 / 58.1 |
| 10 | 5 385 / 5.7 | 9 626 / 11.6 | 55 247 / 63.3 |
| 100 | 11 198 / 12.2 | 11 666 / 13.4 | 55 247 / 58.7 |
| 500 | 31 007 / 36.3 | 20 638 / 22.4 | 55 247 / 62.6 |
| 1 000 | 51 957 / 58.6 | 31 676 / 33.3 | 55 247 / 57.7 |
| 2 500 | 89 520 / 105.9 | 63 534 / 86.4 | 55 247 / 59.4 |
| 5 000 | 109 751 / 125.2 | 107 689 / 110.0 | 55 247 / 64.5 |

All rankings agreed with the reference, and every top-k output equalled the first k of the
full sort.

**Interpretation.**
* **Merge Sort** used the fewest comparisons in every case. On sorted and reverse input it
  needs only about half as many (0.49-0.52 n log₂ n), because each merge ends as soon as one
  run is used up. Its count still grows as n log n, matching Θ(n log n).
* **Heap Sort** made about 1.7-1.8 n log₂ n comparisons in every order. It is insensitive to
  input order, which matches its Θ(n log n) bound for all inputs, but it has the largest
  constant (two comparisons per sift-down level). It is the slowest of the three here despite
  needing no buffer.
* **Quick Sort with the middle pivot** stayed at 0.9-1.2 n log₂ n in all orders. Sorted and
  reverse input are its best cases, because the middle element is the true median.
* **The pivot rule matters.** "First element" costs exactly n(n−1)/2 = 499 500 comparisons
  on reverse input at n = 1 000, the textbook O(n²) worst case, 57× the middle-pivot count.
  Median-of-three looks safe but grew from 2.5 to 5.5 n log₂ n on sorted input as n went
  from 1 000 to 10 000, so it grows faster than n log n. The three-way partition swaps larger
  elements to the end, which reverses them and creates patterns that defeat median-of-three.
  This measurement is why we chose the middle pivot.
* **Duplicates.** Because racer IDs make the order total, "duplicate-heavy" standings contain
  no truly equal keys. Comparison counts barely change, but each comparison reads more fields
  before deciding (higher `fieldDepth`), so the time per comparison rises by about 10-40 %.
* **Top-k.** For small k the size-k heap is clearly best: k = 10 takes 5 385 comparisons
  against 55 247 for a full sort, 10× fewer, as O(n log k) predicts. As k approaches n,
  log k approaches log n and the heap loses: at k = 1 000 it already matches the full sort,
  and at k = n it costs twice as much. Heapify + k pops is better for middle k (k = 500-1 000)
  because the O(n) heapify is cheaper than n insertions. For the dashboard (k ≤ 10 out of
  ≤ 10 racers) every method is under a millisecond, so we use the size-k heap for clarity and
  measured its advantage on larger n.

**Limitations.** Python timings include interpreter overhead, and some rows have a standard
deviation of 10-40 % (see `stdMs`). We base the growth claims on the deterministic comparison
counts, not on single timings. The comparator is a Python function call, so absolute times are
dominated by comparison cost.

**Conclusion.** All three sorts and both top-k methods produce identical rankings under the
common comparator. Merge Sort is the best primary ranking (fewest comparisons, stable,
predictable). Quick Sort needs a sensible pivot to avoid quadratic behaviour. The size-k heap
is the right tool when k is much smaller than n.

---

## Advanced Challenge 1: Automatic track generation

`python -m experiments.challenge1_trackgen` regenerates the three circuits and logs the
pipeline statistics shown in Act 4 (`ch1_circuits.csv`, picture `ch1_circuits.png`). It also
shows invalid candidates being **rejected and why** (`ch1_rejections.csv`):

| Candidate | Rejected at | Reason |
|---|---|---|
| k = 1 nearest-neighbour candidate roads | generator: connectivity | candidate graph has 13 components; Kruskal would build a spanning forest, not one tree (`ch1_rejected_forest.png`) |
| only 14 ring points | generator: lap | longest fundamental cycle has only 18 vertices (need 20) |
| Lakeside Oval with checkpoint 5's roads removed | validator | all-reachable (vertex unreachable), ordered-checkpoints (leg cp4 → cp5 unreachable in the directed graph), two-routes, fuel-plan |
| Twin Peaks with main road 3 made one-way backwards | validator | racing-lines: the main route is no longer a simple directed lap |
| Hairpin Drop without fuel stations | validator | minimum-content (no fuel station); fuel-plan (runs dry on road 18 within two laps) |
| `data/sample_circuit.json` | validator | fuel-plan: runs dry on road 5 (needs more than 100 fuel between refuelling points) |

The generator is deterministic. `(spec, seed)` always gives the same file, and a test
regenerates the three committed files and compares them byte for byte. The Algorithm Lab's
"Track generator" entry animates the same `generate_steps` generator: points, candidate roads,
Kruskal accepts and rejects, the lap loop, shortcuts, then every backtracking try, prune and
backtrack.

---

## 9. Limitations, advanced challenges and future work

**Limitations.**
* Generated circuits are planar ring-shaped networks. The generator cannot produce
  figure-of-eight layouts with crossings (bridges and tunnels) or long point-to-point stages.
* The validator proves that *one* feasible fuel plan exists (filling up at every station).
  It does not prove that every opponent strategy is fuel-safe under every event; the race
  engine's recovery rule covers that case.
* The two-routes check uses Member 1's bounded alternative-route search (exponential in the
  worst case, so it has limits). On very large generated graphs it could miss an alternative
  that exists.
* Timings are from CPython on one laptop. The comparison counts are exact, but the absolute
  times would differ on other machines.
* Backtracking stages use fixed variable orders. Smarter heuristics (most-constrained variable
  first, forward checking) were not needed at this size.

**Advanced challenges completed.** Challenge 1 (automatic generation, with rejected
candidates; Member 3). Challenge 2 (multi-objective presets; Member 1). Challenge 3 (live
top-k during the race; Member 2. The Racing Screen's live panel calls Member 3's `top_k`
with the common comparator, so the whole game uses one ranking order).

**Future improvements.** Generate circuits with elevation or bridges. Let the player choose a
seed and shape in the menu and race the result immediately. Use incremental standings with a
balanced BST or an indexed heap, so live ranking is O(log n) per result. Add forward checking
to the backtracker to cut stage-A nodes further.

---

## 10. Conclusion

Every mandatory algorithm has a functional role in the game. BFS and DFS explore circuits and
validate them. Dijkstra and A* drive every racer and the Route Planner. DP and greedy advise
pickups and refuelling, and the event heap runs the race. Kruskal and backtracking build the
circuits. Merge, Quick and Heap Sort, and the size-k heap, produce the standings. The
Algorithm Lab steps through the same functions that gameplay runs. The tests check each
algorithm against an independent oracle, and the five experiments measure counters that match
the theoretical complexity. The championship flow ties these together: a validated circuit,
four deterministic racers, events and recalculation, scoring under one comparator, and ranked
standings.

### References and acknowledgements

* T. H. Cormen, C. E. Leiserson, R. L. Rivest, C. Stein, *Introduction to Algorithms*, 3rd ed.,
  MIT Press: Kruskal and union-find (ch. 21, 23), heaps and heapsort (ch. 6), quicksort
  (ch. 7), merge sort (ch. 2).
* R. E. Tarjan, "Depth-first search and linear graph algorithms", *SIAM J. Computing* 1(2),
  1972: bridges / low-link.
* E. W. Dijkstra, *A Discipline of Programming*, 1976: the three-way ("Dutch national flag")
  partition.
* J. L. Bentley, M. D. McIlroy, "Engineering a sort function", *Software: Practice and
  Experience* 23(11), 1993: pivot selection and median-of-three pitfalls.
* Course project specification "Smart Racing Championship", DAA, Fall 2026.
* Libraries: Python 3 standard library; pygame-ce (LGPL 2.1) for the screens; matplotlib
  (PSF-style licence) for charts. No third-party code or assets were copied. All circuits
  are generated by our own code.
