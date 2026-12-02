# Pickup planning and race-event scheduling

## Measurement conditions

Both studies ran on an Intel Core i3-1115G4 (two cores, four logical CPUs), x86-64 Linux 7.0.0-44-generic, with CPython 3.12.3. Each case used seed 7 where randomness was needed, one discarded warm-up and seven measured runs on the same input. The scripts measured wall-clock time with `perf_counter_ns`. Input generation, correctness checks, file access, plotting and rendering were outside the timed intervals. Each summary CSV includes the mean, median and population standard deviation in milliseconds. Timing varies with machine load.

## Experiment 3 — How much pickup benefit does greedy give up?

**Objective.** At a branch, a pickup offers a benefit score and costs whole seconds of extra driving. Both race planners receive the same available items and detour budget. Each item can be taken once. This study uses the single-budget version of the planning problem. During a race the planner can also constrain the number of free nitro slots.

**Inputs and procedure.** The three hand-worked cases below use the assignment example and the team's two counterexamples. For the size sweep, we drew integer costs uniformly from 0–12 seconds and benefits from 0–40 points. The first 6, 12, 24, 48 and 96 items from the same seeded list were each tested with budgets of 0, 10, 40 and 100 seconds. The race's `select_pickups` function ran with step emission disabled. Its timings include input validation, sorting, planner initialization and reconstruction. Solver order rotated between repetitions. For up to 12 items we also timed independent enumeration of every subset. Outside the timer we checked that the returned IDs were distinct, fit the budget, and summed to the reported cost and benefit.

| Case | A, B, C as (cost, benefit) | Budget | Greedy selection → benefit | DP selection → benefit | Exhaustive best | DP cells |
|---|---|---:|---|---|---:|---:|
| Assignment | (6, 30), (5, 24), (5, 24) | 10 | A → 30 | B + C → 48 | 48 | 33 |
| Team example 1 | (3, 7), (4, 8), (4, 8) | 8 | A + B → 15 | B + C → 16 | 16 | 27 |
| Team example 2 | (2, 7), (3, 9), (3, 9) | 6 | A + B → 16 | B + C → 18 | 18 | 21 |

In the assignment example A has the best ratio, 5 points per second. Taking it leaves four seconds, too little for either remaining pickup. B and C each return 4.8 points per second and together spend the full ten seconds for 48 points. The CSV uses IDs 1, 2 and 3 for A, B and C.

| Generated pickups | Budget | DP cells | DP benefit | Greedy benefit | DP mean (ms) | Greedy mean (ms) | Exhaustive mean (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 | 10 | 132 | 138 | 138 | 0.071 | 0.089 | 2.895 |
| 12 | 100 | 1,212 | 176 | 176 | 0.340 | 0.047 | 3.652 |
| 96 | 0 | 96 | 190 | 190 | 0.076 | 0.503 | — |
| 96 | 10 | 1,056 | 467 | 467 | 0.260 | 0.450 | — |
| 96 | 40 | 3,936 | 769 | 769 | 1.079 | 0.442 | — |
| 96 | 100 | 9,696 | 1,114 | 1,111 | 2.951 | 0.468 | — |

![Pickup benefits for the three counterexamples and mean DP runtime by item count and budget](../experiments/results/exp3_pickups.png)

**Interpretation.** DP matched the highest exhaustive benefit on all 11 small cases. Greedy lost benefit on 4 of the 20 generated cases and on all three hand-worked cases. At 96 pickups and zero budget, the 190 points came entirely from free pickups. Holding those 96 items fixed and increasing the budget from 10 to 100 grew the DP table from 1,056 to 9,696 evaluated cells. Greedy considered 96 items at each budget.

**Complexity and limits.** For `m` items and integer budget `B`, DP evaluates exactly `m × (B + 1)` cells, excluding the initial row. Keeping all rows for reconstruction takes O((m + 1)(B + 1)) space. Its preliminary item-ID sort can also take O(m log m) time. Greedy sorts by benefit per second and scans the result, taking O(m log m) time for these bounded integers. Exhaustive search checks 2^m subsets and may visit m items per subset, which is why the cutoff was 12. The generated cases share a single random list, so their loss frequency only describes this workload. For race advice where every benefit point counts, DP provides an exact selection under the chosen budget. Greedy took less time at the largest budget and sometimes left achievable benefit on the table.

**Conclusion.** DP is the right planner for pickups: it returned the exhaustive optimum on every small case, while greedy was strictly worse on the assignment example, both team examples and 4 of the 20 generated cases. DP's work is exactly m × (B + 1) cells and stayed under 3 ms at 96 pickups with budget 100, so it is fast enough to run at every branch during a race.

[Individual timings, selections and counters](../experiments/results/exp3_raw.csv) · [Full summary](../experiments/results/exp3_summary.csv)

## Experiment 4 — What does it cost to schedule and fire track events?

**Objective.** The race uses a binary min-heap ordered by trigger time, lower numerical priority, then insertion sequence. This experiment measures heap insertion and extraction and checks what players would experience when several events are due together.

**Inputs and procedure.** For each count below we sampled event kinds uniformly from the six race rules. Trigger times were uniform integers in `0 .. floor(n/4) − 1`, so many events shared a timestamp. Each kind used a valid target from `data/demo_race.json`. Both workloads received the same initial events.

- **Heap insert and extract.** Starting with a fresh empty gameplay heap and prebuilt event tuples, time all pushes, then time all pops. These intervals include sifting, counter maintenance and internal list growth. One heap operation means one push or pop. A comparison counts one comparison of two keys during sifting.
- **Live schedule and dispatch.** Start with a fresh circuit and queue. Time all calls to `EventQueue.schedule`, including validation and event creation. Mark every tenth activation cancelled outside the timer, then time `batches_until` through the final deadline. Dispatch includes applying changes to the graph, popping cancelled entries, and creating and processing expiries. Loading the graph and constructing the empty queue happen before timing.

| Initial events | Heap insert mean (ms) | Heap extract mean (ms) | Insert comparisons | Extract comparisons | Live schedule mean (ms) | Live dispatch mean (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 128 | 0.046 | 0.146 | 267 | 1,182 | 0.385 | 0.884 |
| 512 | 0.219 | 0.809 | 1,130 | 6,714 | 1.606 | 4.906 |
| 2,048 | 1.000 | 4.344 | 4,654 | 34,962 | 7.327 | 21.900 |
| 8,192 | 4.682 | 23.062 | 18,584 | 172,361 | 32.258 | 103.017 |
| 32,768 | 18.183 | 116.991 | 74,759 | 820,122 | 148.332 | 480.113 |

![Mean insertion and extraction time for each event count and comparisons per operation](../experiments/results/exp4_heap.png)

**Ordering check.** A separate replay built the expected stream with a regular sort. It omitted cancelled activations, added one expiry for each surviving temporary effect using the specified delay, and assigned expiry IDs in activation order. Every live timestamp batch had to match its reference tuple sequence, including kind, target and originating effect ID. This detects incorrect priority, reversed insertion order within a tie, split batches, and missing or unexpected events.

All five replays matched. At 32,768 initial events, 29,492 activations and 19,616 expiries fired. There were 18,822 adjacent pairs sharing both timestamp and priority, where sequence decided the order. The queue made 52,384 pushes and 52,384 pops. The 3,276 cancelled activations accounted for the difference between physical pops and events delivered. Each retained its heap slot until it reached the top and generated no expiry.

**Complexity and limits.** A push or pop can sift through O(log n) heap levels. At the smallest and largest sizes, insertion averaged 2.09 and 2.28 key comparisons per event, while extraction averaged 9.23 and 25.03. On these randomly ordered inputs most insertions moved only a short distance. Extraction repeatedly moved a replacement down the heap, often comparing both children. The worst-case bound for filling and draining n entries is O(n log n). Lazy cancellation costs expected O(1) to mark in the pending dictionary and retains memory until extraction. The live dispatch time also depends on how many effects overlap on each target. These results describe a single circuit and an up-front schedule. The race also spends time moving cars and replanning routes.

**Conclusion.** The binary heap fired every replay in exact (triggerTime, priority, insertionSequence) order, including equal timestamps, cancellations and expiries. Comparisons per operation grew logarithmically, as expected, and even 32,768 scheduled events were dispatched in under half a second (about 15 µs per scheduled event), so event processing costs almost nothing during a race.

[Individual timings and operation counts](../experiments/results/exp4_raw.csv) · [Full summary](../experiments/results/exp4_summary.csv) · [Ordering, cancellation and expiry counts](../experiments/results/exp4_queue_checks.csv)

## Reproduce the measurements

From the repository root, use the commands below. The CSVs require only Python. Installing matplotlib also regenerates the charts.

```bash
python -m experiments.exp3_dp_greedy --output-dir /tmp/racing-exp3
python -m experiments.exp4_event_queue --output-dir /tmp/racing-exp4
```
