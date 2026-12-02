# The race engine and live championship standings

## 4.2 Race rules and opponents

Lakeside Oval, Twin Peaks and Hairpin Drop each have ten ordered checkpoints and at least two designated shortcuts. Every race starts four drivers at Start with 100 fuel and one nitro charge. A driver can only enter an open road in a permitted direction and must have enough fuel for the entire traversal. Reaching a checkpoint only advances progress if it is the next required one. Crossing Finish counts a lap once the driver has visited every required checkpoint in order. Drivers return to Start before they can credit a checkpoint for the next lap. The second and subsequent lap times include that return drive. Each race defaults to two laps, and the engine accepts an optional time limit.

| Driver | Road choice | Refuelling |
|---|---|---|
| Human | Chooses the next legal road at each vertex. The clock pauses while the player chooses. | Buys on demand at an available station. |
| Fixed route | Uses the authored main route and its listed detour if a main road closes. | First available station on route below 25 fuel. |
| Shortcut | Takes the first open designated shortcut at its entrance and uses the main route when the shortcut is closed. | First available station on route below 25 fuel. |
| Minimum distance | Recomputes the shortest available route to the next checkpoint, Finish or Start with the Navigator's Distance preset. | First available station ahead on the chosen route below 25 fuel. |

The headless player uses the Navigator and resource advice to choose roads and stops. Road fuel is multiplied by `1 + 0.1 × (effective difficulty − 1)` and rounded up once per traversal to the nearest tenth. All drivers can buy up to 40 fuel units once per active-station visit, capped by free tank capacity. A nonzero purchase costs five simulated seconds. An accepted sale completes if a station goes offline mid-stop. A deadline before completion leaves the tank unchanged. One nitro charge lasts four simulated seconds, allows up to 1.5× speed under the road's speed cap and doubles fuel consumption over the boosted portion. A driver can hold up to three charges. Simultaneous arrivals resolve in racer-ID order, so the first eligible arrival receives a shared pickup.

The engine checks for a legal detour when a preferred road becomes unusable and searches for a fuel-feasible path through active stations when needed. A stranded driver can wait for the earliest pending track change that permits progress. The recovery check previews changes on a copy of the queue and Navigator and accounts for boost expiry. Waiting counts toward the race clock. The result is DNF if recovery fails or the time limit expires. The manual **W** command preserves a player's decision when a usable route exists and there is no change to wait for.

Finishers are classified by finish time and then racer ID. DNFs follow by most laps completed, most checkpoints reached for the current lap, lowest elapsed time and lowest ID. In the championship, finishers receive 25, 18, 15, 12, 10, 8, 6, 4, 2 or 1 point according to place. This implementation awards zero points for a DNF and zero bonus points. A completed lap from a DNF can still count toward the fastest-lap tie-break.

## Act 3 — Resource planning

### Pickup selection

An optional pickup has a cost equal to its extra driving time rounded up to the next whole second and a utility score supplied in the circuit. The planner counts the free inventory slots, reserves space for active pickups on the main route and evaluates available branches. Detour seconds, fuel and nitro slots are tracked separately.

For the first `i` items and budget `b`, let `dp[i][b]` be the highest total benefit. Initialize `dp[0][b] = 0`. When an item of cost `c` and benefit `v` fits, store the maximum of `dp[i-1][b]` and `dp[i-1][b-c] + v`. Otherwise inherit the previous row. When inventory binds, add the remaining slot count to the state and consume one slot in the take transition. Each take uses the previous item row, so a pickup can only be selected once, even at zero cost. Trace changed cells backwards to reconstruct IDs. The table evaluates `m × (B + 1)` states for `m` pickups and budget `B`, with a factor of `s + 1` when the slot cap `s` binds. Reconstruction keeps every row in memory. The method is pseudo-polynomial in the numeric budget.

Greedy takes positive-benefit zero-cost pickups first, then visits pickups in decreasing exact benefit-to-cost ratio and breaks ties by lower ID. It takes an item if space and budget remain. Sorting costs O(m log m) and the scan costs O(m). At budget 10, greedy spends six seconds on A for 30 points and leaves four unusable seconds. DP picks B and C for 48 points. The team cases, exhaustive verification and measured performance are in [Experiments 3 and 4](member2_experiments.md).

### Refuelling on a fixed route

For each route boundary `j`, the DP maps arrival fuel `f` to the smallest number of paid stops reaching that state. Initially only the racer's current fuel is reachable. At a legal station, try buying zero or the maximum allowed quantity. At other vertices only zero is allowed. Subtract the next road's unboosted fuel use. Discard negative fuel and keep the cheapest label and its parent for each reachable remainder. At the destination choose the fewest stops, preferring more fuel when tied, and reconstruct the purchases.

For any positive purchase, buying the maximum costs the same five seconds. Greater fuel can reproduce any later feasible plan with equal or fewer stops because carrying fuel has no penalty and a later sale can be reduced to fit the tank. The DP therefore evaluates at most two transitions per reachable state. There are 1,001 possible fuel levels in a 100-unit tank with tenths precision, giving O(L × 1,001) time and reconstruction space for `L` roads. An empty layer means the supplied route is infeasible.

The headless driver applies the first decision and plans again at the next vertex using the live graph and current fuel. It checks fuel for the selected branches and falls back to the original route if those branches make the plan infeasible. Advice may also include a return and the following lap when needed for the fuel calculation. `pickup_steps` and `refuel_steps` emit table updates for the Algorithm Lab and run the same algorithms used by `select_pickups` and `refuel_plan` in gameplay.

## Act 4 — Event heap and integration

The race shares a single counted binary min-heap. Each entry uses `(trigger time, priority, insertion sequence)` as its key. Push and pop take O(log n) for `n` pending heap entries. The engine validates each event's target, timestamp and payload. Activating a temporary effect schedules an expiry under a fresh sequence number and stores the originating effect ID. Oil, speed caps and temporary blockages stay independent. When an effect expires, the remaining effects still apply. Each road uses the strongest active difficulty, obstacle and speed penalties over its baseline. A shortcut gate and a road blockage can both prevent entry. Service availability follows the newest active command.

Cancellation removes the pending ID in expected O(1) time. The stale heap entry occupies its slot until it reaches the root and is discarded. This saves the work of maintaining a heap index by event ID. A same-time batch is fully applied before arrivals and new departures. A car already driving uses the conditions captured when it entered the road. The next decision uses the updated Navigator, so changes propagate without rebuilding the graph. The event step generator used in gameplay exposes those same complete batches and the heap counters. [Queue timings, tie checks and raw data](member2_experiments.md#experiment-4--what-does-it-cost-to-schedule-and-fire-track-events)

## Step 9 — Integration verification

| Scenario | Verification |
|---|---|
| Full race and multiple laps | All four cars finish two laps on each circuit with either pickup planner. Replaying identical inputs produces the same event and action trace. |
| Ordered checkpoints | An early trip to Finish after skipping a checkpoint earns zero laps. A two-lap fixture validates the return-road time. |
| Dynamic closures and fuel | A closed shortcut sends the shortcut driver back to the main route. The distance driver reroutes and the fixed driver uses its authored detour. Tests cover shared pickups, fuel exhaustion, unavailable services and expiry. |
| DNF and scoring | With a 210-second deadline on Harbor Loop, one car finishes, three time out and only the finisher scores. Re-recording a completed round awards its points once. |
| Playable championship | Pygame tests drive all three circuits and compare the panel with a full sort. The main menu tests complete Quick Race and Championship, then compare the dashboard with the Racing Screen's confirmed results. |

The two-lap replay on the integrated circuits produced these points with the headless player using its route advice.

| Driver | Lakeside Oval | Twin Peaks | Hairpin Drop | Total |
|---|---:|---:|---:|---:|
| Shortcut | 25 | 18 | 18 | 61 |
| Player | 15 | 25 | 12 | 52 |
| Fixed route | 12 | 12 | 25 | 49 |
| Minimum distance | 18 | 15 | 15 | 48 |

Run the full verification with `python -m unittest discover -s tests -t .` after installing pygame-ce. [Completed championship screenshot from the original Member 2 circuits](screenshots/06_championship_result.png)

## Challenge 3 — Live top-k standings

The Racing Screen shows three leaders by default. **K** cycles through one to four. At the start of each round, the panel shows previously confirmed points. After race progress begins, it shows the totals the drivers would receive at their current positions. Finishers rank ahead of active drivers, who are ordered by lap and checkpoint progress, elapsed time and ID. DNFs are last. The projection changes with checkpoint, lap and finish updates and leaves confirmed totals intact. When the last driver gets a result, the race is recorded once. **Enter** moves to the next circuit and the final round displays the champion.

The size-k min-heap stores the best `k` championship entries seen so far, with the weakest at its root. Compare each new entry with the root and replace the root if the entrant ranks higher. Extract the heap in reverse order to display the leaders. The common key is higher points, more wins, lower sum of finish positions, lower best fastest-lap time, then lower racer ID. Both the heap and the reference full sort use that key. Worst-case time is O(n log(k + 1)) including output and the heap retains O(k) entries. The full sort has O(n log n) worst-case time and materializes all n entries. [Projected standings screenshot](screenshots/05_live_top_k.png)

### Heap versus full sorting

The same `top_k` function that drives the panel was compared with Python's `sorted` on the four real two-lap championship entries and generated groups of 64, 1,024 and 8,192 entries. Seed 7 samples from 32 score profiles with repeated metrics so some comparisons reach the racer-ID tie-break. We tested `k = 1, 3, floor(n/2), n−1, n`, skipping duplicates. Each result was checked against the full ranking. We took seven timing samples after one warm-up, alternated method order and batched smaller queries to reduce clock overhead. Times exclude data generation, rendering, result checks and file I/O. The benchmark ran on an Intel Core i3-1115G4 under CPython 3.12.3 on x86-64 Linux 7.0.0-44-generic.

| Entries | k | Heap mean (ms) | Full sort mean (ms) |
|---:|---:|---:|---:|
| 4 | 3 | 0.00718 | 0.00132 |
| 1,024 | 3 | 0.95026 | 0.56306 |
| 1,024 | 1,023 | 14.07586 | 0.50287 |
| 8,192 | 3 | 5.91895 | 6.19470 |
| 8,192 | 8,191 | 141.44459 | 6.20390 |

The four-car race's default top three took about seven microseconds with the shared counted heap. Python's native full sort was faster on that grid. For 8,192 entries at k=3 the two timings were close. Near k=n most entries have to be kept and extracted, so the bounded heap loses its small buffer advantage. The timings compare the shared Python heap and its per-comparison counters with CPython's native sort, which evaluates the equivalent ranking key once per entry. Use `python -m experiments.live_top_k --output-dir /tmp/racing-top-k` to repeat them.

[Individual timing samples](../experiments/results/live_top_k_raw.csv) · [Full benchmark summaries](../experiments/results/live_top_k_summary.csv)

## Testing (Member 2)

`python -m unittest discover -s tests -t . -p "test_m2_*.py" -v` runs **55 tests, all passing**. The full
suite (`-p "test_*.py"`) runs 191 tests on the merged `main`.

| Spec 9.1 item | Test(s) |
|---|---|
| insufficient fuel | `test_insufficient_fuel_rejects_departure_and_offers_recovery` |
| full tank, unavailable station | `test_full_tank_and_unavailable_station`, `test_accepted_stop_finishes_during_outage`, `test_interrupted_refuel_never_credits_purchase` |
| capacity limit | `test_station_limit_granularity_and_one_purchase_per_visit`, `test_pickup_capacity_and_availability` |
| zero-cost pickup | `test_free_items_and_ratio_ties`, `test_zero_time_road_charges_normal_fuel` |
| infeasible plan | `test_infeasible_recovery_terminates_with_reachable_station_cycle`, `test_refuelling_against_every_purchase` |
| DP matches exhaustive search | `test_small_cases_against_all_subsets`, `test_refuelling_against_every_purchase` |
| greedy strictly worse (A/B/C + 2 team cases) | `test_three_greedy_counterexamples` |
| recommendations feasible in gameplay | `test_advice_replays_as_legal_player_actions`, `test_feasible_fuel_detour_with_station` |
| simultaneous events, deterministic ties | `test_same_time_priority_sequence_and_default_expiries`, `test_fractional_expiry_joins_the_same_timestamp_batch`, `test_finish_entered_edge_and_route_once_after_simultaneous_changes` |
| cancellation (lazy deletion) | `test_lazy_cancellation_does_not_create_an_expiry` |
| expiration | `test_collected_booster_and_its_old_expiries`, `test_exact_arrival_expiry_precedes_collection`, `test_partial_boost_then_expiry_mid_edge` |
| missing / invalid targets | `test_invalid_targets_values_and_times_leave_queue_untouched` |
| overlapping effects | `test_overlap_restores_original_road_modifiers`, `test_independent_blockages_override_open_shortcut`, `test_last_active_station_command_wins_in_trigger_order` |
| all six event kinds, replay determinism | `test_demo_replays_identically_and_uses_all_six_event_kinds`, `test_complete_tracks_and_reproducible_four_car_races` |
| complete race, multiple laps | `test_two_laps_include_the_return_road`, `test_keyboard_race_and_standings_across_all_three_circuits` |
| ordered checkpoints | `test_order_and_early_finish`, `test_checkpoint_prefix_then_wait_for_reopening` |
| DNF / time limit | `test_timeout_mid_edge`, `test_timeout_charges_distance_and_keeps_last_vertex`, `test_finished_cars_score_and_timed_out_cars_get_zero`, `test_deadline_during_wait_does_not_fire_later_reopening` |
| road closure during the race | `test_blocked_return`, `test_shortcut_fallback_distance_reroute_and_fixed_detour`, `test_player_can_wait_for_a_blocked_road_to_reopen` |
| opponents 1-3 | `test_shortcut_fallback_distance_reroute_and_fixed_detour`, `test_opponents_buy_at_the_first_on_route_station_below_threshold`, `test_minimum_distance_can_choose_a_slower_road` |
| championship standings | `test_each_championship_tie_breaker`, `test_real_two_lap_rounds_accumulate_points_once`, `test_heap_matches_full_sort_for_repeated_scores` |

## Screenshots

### Earlier phase (Member 2's original circuits, before integration)

| File | Shows |
|---|---|
| `screenshots/05_live_top_k.png` | live top-k panel with projected points during a race |
| `screenshots/06_championship_result.png` | completed championship on the original Member 2 circuits |

### Final integrated build (team circuit Lakeside Oval, `py -m gui.racing --championship`)

Taken in order during one race (round 1 of 3, 2 laps, speed 4x). The player is YOU (green); the opponents are FIXED (orange), SHORTCUT (blue) and DISTANCE (pink).

| File | Race time | Shows |
|---|---|---|
| `screenshots/m2_racing_lakeside_oval_1_start.png` | 0.0 s | all four cars on Start with 100 fuel and 1 nitro; the top-3 panel shows confirmed points (0 for everyone) before the race begins |
| `screenshots/m2_racing_lakeside_oval_2_no_fuel_here.png` | 5.8 s | pressing R away from a station is refused ("No fuel available here"); the panel has switched to projected points |
| `screenshots/m2_racing_lakeside_oval_3_choose_road.png` | 10.5 s | the player picks the next legal road from the list, with its fuel cost |
| `screenshots/m2_racing_lakeside_oval_4_pit_stop_shortcut_event.png` | 15.5 s | a pit stop at a fuel station (fuel back to 100.0); the shortcut event at 12 s closed the 6-7 shortcut (red) |
| `screenshots/m2_racing_lakeside_oval_5_overtake_standings_change.png` | 24.1 s | after the stop the opponents pass the player, and the projected top 3 updates at once (FIXED, SHORTCUT, DISTANCE) |
| `screenshots/m2_racing_lakeside_oval_6_road_blockage_event.png` | 40.9 s | the event log shows a road blockage (25 s) and a speed restriction (40 s); blocked roads are drawn red |
| `screenshots/m2_racing_lakeside_oval_7_top4_with_k.png` | 77.9 s | K pressed to show the top 4 instead of 3; oil spill and speed-restriction events from the heap are listed in trigger order |
