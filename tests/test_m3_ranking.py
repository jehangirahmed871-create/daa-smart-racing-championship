"""Member 3: comparator, scoring, Merge/Quick/Heap Sort and top-k (Section 9.1 'Sorting')."""
import itertools
import random
import unittest

from championship import (ChampionshipEntry, Comparator, RaceOutcome, Season, classify,
                          compare_entries, compute_standings, from_round_rows, heap_sort,
                          merge_sort, points_for, quick_sort, rank, ranking_key, top_k,
                          top_k_heapify, POINTS_TABLE)
from championship.sorting import heap_sort_steps, merge_sort_steps, quick_sort_steps
from championship.topk import top_k_steps
from common.steps import run_to_completion

SORTS = [merge_sort, quick_sort, heap_sort, lambda xs, c=None: quick_sort(xs, c, pivot="first"),
         lambda xs, c=None: quick_sort(xs, c, pivot="median3")]


def E(rid, pts=0, wins=0, possum=0, best=None):
    return ChampionshipEntry(rid, pts, wins, possum, best)


def ids(xs):
    return [e.racer_id for e in xs]


def random_entries(n, seed, dup=False):
    rng = random.Random(seed)
    out = []
    for r in range(n):
        if dup:      # few distinct values -> many entries equal except for the id
            out.append(E(r, rng.choice((10, 25)), rng.choice((0, 1)), rng.choice((5, 9)),
                         rng.choice((None, 70.5))))
        else:
            out.append(E(r, rng.randint(0, 200), rng.randint(0, 8), rng.randint(3, 90),
                         rng.choice((None, round(rng.uniform(60, 80), 2)))))
    rng.shuffle(out)
    return out


class TestComparator(unittest.TestCase):
    def test_each_rule_in_order(self):
        self.assertLess(compare_entries(E(9, 30), E(1, 20)), 0)                    # points
        self.assertLess(compare_entries(E(9, 30, 2), E(1, 30, 1)), 0)              # wins
        self.assertLess(compare_entries(E(9, 30, 1, 5), E(1, 30, 1, 8)), 0)        # position sum
        self.assertLess(compare_entries(E(9, 30, 1, 5, 70.0), E(1, 30, 1, 5, 71.0)), 0)  # lap
        self.assertLess(compare_entries(E(1, 30, 1, 5, 70.0), E(9, 30, 1, 5, 70.0)), 0)  # id
        self.assertEqual(compare_entries(E(4, 1), E(4, 1)), 0)

    def test_no_lap_ranks_after_any_lap(self):
        self.assertLess(compare_entries(E(9, 10, 0, 4, 99.9), E(1, 10, 0, 4, None)), 0)

    def test_matches_ranking_key_on_all_pairs(self):
        xs = random_entries(40, 3, dup=True)
        for a, b in itertools.product(xs, xs):
            c = compare_entries(a, b)
            k = (ranking_key(a) > ranking_key(b)) - (ranking_key(a) < ranking_key(b))
            self.assertEqual(c, k)

    def test_counts_comparisons_and_tie_breaks(self):
        c = Comparator()
        c.compare(E(1, 5), E(2, 5))
        c.compare(E(1, 6), E(2, 5))
        self.assertEqual(c.comparisons, 2)
        self.assertEqual(c.tie_breaks, 1)

    def test_accepts_dicts_and_camel_case(self):
        a = {"racerId": 2, "totalPoints": 10, "wins": 1, "sumOfFinishPositions": 3,
             "bestFastestLap": 70.0}
        b = {"racerId": 1, "totalPoints": 10, "wins": 1, "sumOfFinishPositions": 3,
             "bestFastestLap": 70.0}
        self.assertGreater(compare_entries(a, b), 0)


class TestSorting(unittest.TestCase):
    def check_all(self, xs):
        expected = ids(sorted(xs, key=ranking_key))
        for fn in SORTS:
            self.assertEqual(ids(fn(xs)), expected)

    def test_empty_and_singleton(self):
        self.check_all([])
        self.check_all([E(3, 10)])

    def test_random_sorted_reverse_duplicates(self):
        xs = random_entries(150, 1)
        self.check_all(xs)
        ordered = sorted(xs, key=ranking_key)
        self.check_all(ordered)
        self.check_all(ordered[::-1])
        self.check_all(random_entries(150, 2, dup=True))

    def test_all_equal_except_id_needs_tie_break(self):
        xs = [E(r, 10, 1, 4, 70.0) for r in (5, 2, 9, 0, 7)]
        for fn in SORTS:
            self.assertEqual(ids(fn(xs)), [0, 2, 5, 7, 9])

    def test_input_not_mutated(self):
        xs = random_entries(30, 4)
        before = ids(xs)
        for fn in SORTS:
            fn(xs)
        self.assertEqual(ids(xs), before)

    def test_merge_sort_is_stable_on_true_ties(self):
        # same racer object twice is the only true tie under the total order
        a = E(1, 10)
        xs = [a, E(0, 20), a]
        self.assertEqual(ids(merge_sort(xs)), [0, 1, 1])

    def test_step_generators_return_same_result(self):
        xs = random_entries(25, 5)
        for steps, plain in ((merge_sort_steps, merge_sort), (quick_sort_steps, quick_sort),
                             (heap_sort_steps, heap_sort)):
            gen = steps(xs, None, True)
            n = 0
            try:
                while True:
                    s = next(gen)
                    self.assertIn("op", s)
                    self.assertIn("array", s)
                    n += 1
            except StopIteration as stop:
                self.assertEqual(ids(stop.value), ids(plain(xs)))
            self.assertGreater(n, 0)

    def test_rank_dispatch_and_stats(self):
        xs = random_entries(50, 6)
        res = rank(xs, "heap")
        self.assertEqual(res.method, "heap")
        self.assertGreater(res.stats["comparisons"], 0)
        with self.assertRaises(ValueError):
            rank(xs, "bubble")

    def test_quick_first_pivot_worst_case_is_quadratic(self):
        xs = sorted(random_entries(200, 7), key=ranking_key)[::-1]       # reverse-sorted
        good = quick_sort(xs).stats["comparisons"]
        bad = quick_sort(xs, pivot="first").stats["comparisons"]
        self.assertGreater(bad, 5 * good)
        self.assertEqual(bad, 200 * 199 // 2)


class TestTopK(unittest.TestCase):
    def test_equals_prefix_of_full_sort(self):
        xs = random_entries(120, 8)
        full = ids(merge_sort(xs))
        for k in (0, 1, 2, 5, 60, 119, 120, 500):
            self.assertEqual(ids(top_k(xs, k)), full[:k])
            self.assertEqual(ids(top_k_heapify(xs, k)), full[:k])

    def test_racer_id_tie_break_in_top_k(self):
        xs = [E(7, 50, 2, 6, 70.0), E(3, 50, 2, 6, 70.0), E(1, 10)]
        self.assertEqual(ids(top_k(xs, 1)), [3])

    def test_bad_k(self):
        for k in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                top_k([E(1)], k)

    def test_size_k_heap_uses_fewer_comparisons_for_small_k(self):
        xs = random_entries(2000, 9)
        c1, c2 = Comparator(), Comparator()
        top_k(xs, 5, c1)
        merge_sort(xs, c2)
        self.assertLess(c1.comparisons, c2.comparisons / 3)

    def test_steps(self):
        xs = random_entries(20, 10)
        res = run_to_completion(top_k_steps(xs, 4, None, True))
        self.assertEqual(ids(res), ids(merge_sort(xs))[:4])


class TestScoring(unittest.TestCase):
    def test_points_table(self):
        self.assertEqual(POINTS_TABLE, (25, 18, 15, 12, 10, 8, 6, 4, 2, 1))
        self.assertEqual([points_for(p) for p in range(1, 12)],
                         [25, 18, 15, 12, 10, 8, 6, 4, 2, 1, 0])
        self.assertEqual(points_for(1, finished=False), 0)

    def test_classify_finish_time_then_id_then_unfinished_rules(self):
        out = classify(1, [
            RaceOutcome(4, "finished", 100.0, 2, 10, 100.0, 49.0),
            RaceOutcome(2, "finished", 100.0, 2, 10, 100.0, 48.0),   # same time, lower id first
            RaceOutcome(1, "finished", 90.0, 2, 10, 90.0, 45.0),
            RaceOutcome(3, "DNF", None, 1, 4, 80.0, 47.0),
            RaceOutcome(5, "running", None, 1, 7, 120.0, None),        # more checkpoints
            RaceOutcome(6, "DNF", None, 1, 7, 110.0, None),            # same cps, less time
        ])
        self.assertEqual([r.racer_id for r in out], [1, 2, 4, 6, 5, 3])
        self.assertEqual([r.points_awarded for r in out], [25, 18, 15, 0, 0, 0])
        self.assertIsNone(out[3].finish_time)

    def test_duplicate_racer_rejected(self):
        with self.assertRaises(ValueError):
            classify(1, [RaceOutcome(1), RaceOutcome(1)])

    def test_fastest_lap_bonus_optional(self):
        outs = [RaceOutcome(1, "finished", 90.0, 2, 10, 90.0, 46.0),
                RaceOutcome(2, "finished", 95.0, 2, 10, 95.0, 44.0)]
        self.assertEqual([r.points_awarded for r in classify(1, outs)], [25, 18])
        self.assertEqual([r.points_awarded for r in classify(1, outs, 1)], [25, 19])

    def test_standings_after_multiple_races(self):
        s = Season({1: "A", 2: "B", 3: "C"})
        s.record_outcomes(1, [RaceOutcome(1, "finished", 90.0, 2, 10, 90.0, 45.0),
                              RaceOutcome(2, "finished", 91.0, 2, 10, 91.0, 44.0),
                              RaceOutcome(3, "DNF", None, 1, 3, 50.0, None)])
        s.record_outcomes(2, [RaceOutcome(2, "finished", 80.0, 2, 10, 80.0, 40.0),
                              RaceOutcome(3, "finished", 85.0, 2, 10, 85.0, 41.0),
                              RaceOutcome(1, "finished", 86.0, 2, 10, 86.0, 42.0)])
        table = {e.racer_id: e for e in s.entries()}
        self.assertEqual((table[1].total_points, table[1].wins, table[1].sum_of_finish_positions),
                         (40, 1, 4))
        self.assertEqual((table[2].total_points, table[2].wins, table[2].best_fastest_lap),
                         (43, 1, 40.0))
        self.assertEqual((table[3].total_points, table[3].sum_of_finish_positions), (18, 5))
        self.assertEqual(ids(merge_sort(s.entries())), [2, 1, 3])

    def test_record_is_idempotent_but_rejects_conflicts(self):
        s = Season()
        res = s.record_outcomes(1, [RaceOutcome(1, "finished", 9.0)])
        s.record(1, res)
        with self.assertRaises(ValueError):
            s.record(1, classify(1, [RaceOutcome(2, "finished", 9.0)]))

    def test_from_round_rows_rederives_points(self):
        class Row:
            def __init__(self, pos, rid, status, t, lap):
                self.race_id, self.racer_id, self.finish_position = 3, rid, pos
                self.status, self.finish_time, self.fastest_lap = status, t, lap
                self.points_awarded = 999          # ignored
        rows = [Row(2, 1, "finished", 50.0, 20.0), Row(1, 0, "finished", 40.0, 19.0),
                Row(3, 2, "DNF", None, None)]
        out = from_round_rows(rows)
        self.assertEqual([(r.racer_id, r.points_awarded) for r in out], [(0, 25), (1, 18), (2, 0)])

    def test_compute_standings_lists_racers_without_results(self):
        e = compute_standings([], {7: "G"}, [7])
        self.assertEqual((e[0].racer_id, e[0].total_points, e[0].name), (7, 0, "G"))


if __name__ == "__main__":
    unittest.main()
