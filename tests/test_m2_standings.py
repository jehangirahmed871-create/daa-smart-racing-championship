import json
import random
import unittest

from pathlib import Path

from championship.comparator import ranking_key
from championship.scoring import ChampionshipEntry, POINTS_TABLE
from championship.topk import top_k
from race import CHAMPIONSHIP_CIRCUITS
from race.grid import GridRace
from race.standings import Championship


class TopKTests(unittest.TestCase):
    def test_each_championship_tie_breaker(self):
        entries = [
            ChampionshipEntry(0, 20, 9, 1, 1.0),
            ChampionshipEntry(1, 25, 0, 1, 1.0),
            ChampionshipEntry(2, 25, 1, 8, 1.0),
            ChampionshipEntry(3, 25, 1, 7, 40.0),
            ChampionshipEntry(4, 25, 1, 7, 39.0),
            ChampionshipEntry(5, 25, 1, 7, 39.0),
        ]
        shuffled = entries[::-1]
        expected_ids = [4, 5, 3, 2, 1, 0]
        self.assertEqual([e.racer_id for e in sorted(shuffled, key=ranking_key)],
                         expected_ids)
        for k in range(len(entries) + 2):
            self.assertEqual([e.racer_id for e in top_k(iter(shuffled), k)], expected_ids[:k])

    def test_heap_matches_full_sort_for_repeated_scores(self):
        rng = random.Random(17)
        entries = [ChampionshipEntry(i, total_points=rng.randrange(6)) for i in range(100)]
        rng.shuffle(entries)
        expected = sorted(entries, key=ranking_key)
        for candidates in ([], entries[:1], entries, expected, expected[::-1]):
            for k in (0, 1, 3, len(candidates), len(candidates) + 1):
                baseline = sorted(candidates, key=ranking_key)[:k]
                self.assertEqual(top_k(candidates, k), baseline)
        with self.assertRaises(ValueError):
            top_k(entries, -1)


class ChampionshipTests(unittest.TestCase):
    def test_real_two_lap_rounds_accumulate_points_once(self):
        championship = Championship()
        totals = [0] * 4
        self.assertEqual(POINTS_TABLE, (25, 18, 15, 12, 10, 8, 6, 4, 2, 1))
        for number, path in enumerate(CHAMPIONSHIP_CIRCUITS, 1):
            grid = GridRace(json.loads(path.read_text(encoding="utf-8")))
            with self.assertRaises(ValueError):
                championship.record(number, grid)
            starts = {entry.racer_id: entry.total_points for entry in championship.project(number, grid)}
            self.assertEqual(starts, dict(enumerate(totals)))
            ordered = grid.run()
            rows = championship.record(number, grid)
            self.assertEqual(championship.record(number, grid), rows)
            for place, (car, row) in enumerate(zip(ordered, rows), 1):
                self.assertEqual((row.race_id, row.racer_id, row.finish_position),
                                 (number, car.id, place))
                self.assertEqual((row.status, row.finish_time, row.bonus_points),
                                 ("finished", car.elapsed, 0))
                self.assertAlmostEqual(row.fastest_lap, min(car.lap_times))
                totals[car.id] += POINTS_TABLE[place - 1]
            self.assertEqual([championship.entries[i].total_points for i in range(4)], totals)
            self.assertEqual(sum(e.wins for e in championship.entries.values()), number)

    def test_finished_cars_score_and_timed_out_cars_get_zero(self):
        harbor = Path(__file__).resolve().parents[1] / "data" / "harbor_loop.json"
        data = json.loads(harbor.read_text(encoding="utf-8"))
        grid = GridRace(data, time_limit=210)
        ordered = grid.run()
        self.assertEqual([c.result.status for c in ordered], ["finished", "DNF", "DNF", "DNF"])
        championship = Championship()
        rows = championship.record(1, grid)
        self.assertEqual([r.points_awarded for r in rows], [25, 0, 0, 0])
        self.assertTrue(all(r.finish_time is None and r.fastest_lap is not None for r in rows[1:]))
        self.assertEqual(sum(e.wins for e in championship.entries.values()), 1)
        self.assertEqual(sum(e.total_points for e in championship.project(1, grid)), 25)
        abandoned = GridRace(data, time_limit=0)
        abandoned.run()
        with self.assertRaises(ValueError):
            championship.record(1, abandoned)
