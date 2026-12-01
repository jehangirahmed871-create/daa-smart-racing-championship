"""Championship Dashboard logic (no pygame, unit-testable).

Shows the last race's results, the full standings and a top-k panel.
  * standings   ranked by the chosen method (Merge Sort by default; M cycles
                Merge -> Quick -> Heap).  All three are run on every refresh
                and the screen shows whether their rankings agree.
  * top-k       size-k heap (O(n log k)) next to the full sort, with the
                comparison counts of both, so Challenge 3's trade-off is visible.
Every ranking uses championship.comparator.Comparator (one total order).

Data sources (no algorithm lives here):
  * a Season filled from real races (the menu harvests the Racing Screen's
    results through championship.scoring.from_round_rows), or
  * demo_engine_season(): three headless races with the race engine
    (Member 2's race.grid.GridRace) on the three circuits, or
  * demo_synthetic_season(): a fixed 10-racer season (full points table,
    includes two racers tied on every field except racer ID).
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional

from championship.comparator import Comparator
from championship.scoring import (FINISHED, DNF, RaceOutcome, Season, from_round_rows)
from championship.sorting import SORTS
from championship.topk import top_k

METHODS = ("merge", "quick", "heap")
ENGINE_NAMES = {0: "YOU", 1: "FIXED", 2: "SHORTCUT", 3: "DISTANCE"}


def demo_synthetic_season() -> Season:
    """10 racers, 3 races.  Racers 3 and 8 end level on points, wins, position
    sum and best lap, so only the racer-ID rule separates them."""
    names = {i: n for i, n in enumerate(
        ["Ayesha", "Bilal", "Chen", "Dara", "Emre", "Farah", "Gul", "Hamza", "Iqra", "Jon"])}
    s = Season(names, "Demo season (10 racers)")
    #          finish order (racer ids), DNFs at the end of the list
    races = [([6, 2, 0, 3, 9, 4, 1, 8, 7], [5]),
             ([2, 6, 4, 8, 0, 9, 3, 1, 5], [7]),
             ([0, 9, 6, 2, 4, 1, 8, 3, 7, 5], [])]
    for rid, (order, dnfs) in enumerate(races, 1):
        outcomes = []
        for pos, racer in enumerate(order):
            lap = 70.0 + ((racer * 7 + rid * 3) % 11) / 10
            if racer in (3, 8):
                lap = 71.5                        # identical best laps
            outcomes.append(RaceOutcome(racer, FINISHED, 300.0 + pos * 4.5 + rid,
                                        2, 10, 300.0 + pos * 4.5 + rid, lap))
        for racer in dnfs:
            outcomes.append(RaceOutcome(racer, DNF, None, 1, 6, 250.0, 75.0))
        s.record_outcomes(rid, outcomes, f"Race {rid}")
    return s


def demo_engine_season(circuit_paths, laps: int = 2) -> Optional[Season]:
    """Three headless 4-racer races with the real race engine (if available)."""
    try:
        from race.grid import GridRace
        from race.standings import classify
    except Exception:
        return None
    s = Season(dict(ENGINE_NAMES), "Engine season (headless)")
    for rid, path in enumerate(circuit_paths, 1):
        with open(path, "r", encoding="utf-8") as f:
            circuit = json.load(f)
        grid = GridRace(circuit, laps=laps)
        grid.run()
        s.record(rid, from_round_rows(classify(rid, grid)), circuit.get("name", path))
    return s


class DashboardState:
    def __init__(self, season: Optional[Season] = None, method: str = "merge", k: int = 3):
        self.season = season or Season(dict(ENGINE_NAMES), "No races yet")
        self.method = method
        self.k = k
        self.message = ""
        self.refresh()

    def set_season(self, season: Season) -> None:
        self.season = season
        self.refresh()

    def cycle_method(self) -> None:
        self.method = METHODS[(METHODS.index(self.method) + 1) % len(METHODS)]
        self.refresh()

    def change_k(self, delta: int) -> None:
        n = max(1, len(self.entries))
        self.k = max(1, min(n, self.k + delta))
        self.refresh()

    def refresh(self) -> None:
        self.entries = self.season.entries()
        self.by_method: Dict[str, list] = {}
        self.stats: Dict[str, dict] = {}
        for m in METHODS:
            res = SORTS[m](self.entries, Comparator())
            self.by_method[m] = list(res)
            self.stats[m] = res.stats
        orders = {m: [e.racer_id for e in r] for m, r in self.by_method.items()}
        self.agree = len({tuple(o) for o in orders.values()}) <= 1
        self.standings = self.by_method[self.method]
        self.k = max(1, min(self.k, max(1, len(self.entries))))
        tk = top_k(self.entries, self.k, Comparator())
        self.topk = list(tk)
        self.topk_stats = tk.stats
        self.topk_matches = [e.racer_id for e in self.topk] == \
            [e.racer_id for e in self.standings[:self.k]]
        self.last_race_id, self.last_results = self.season.last_race()

    def standings_rows(self) -> List[dict]:
        rows = []
        for pos, e in enumerate(self.standings, 1):
            rows.append({"pos": pos, "racer": e.racer_id, "name": self.season.name_of(e.racer_id),
                         "points": e.total_points, "wins": e.wins,
                         "posSum": e.sum_of_finish_positions,
                         "bestLap": "-" if e.best_fastest_lap is None else f"{e.best_fastest_lap:.2f}",
                         "races": e.races})
        return rows

    def last_race_rows(self) -> List[dict]:
        rows = []
        for r in self.last_results:
            rows.append({"pos": r.finish_position, "racer": r.racer_id,
                         "name": self.season.name_of(r.racer_id), "status": r.status,
                         "time": "-" if r.finish_time is None else f"{r.finish_time:.2f}",
                         "lap": "-" if r.fastest_lap is None else f"{r.fastest_lap:.2f}",
                         "points": r.points_awarded})
        return rows

    def tie_break_pairs(self) -> List[tuple]:
        """Adjacent standings decided only by the racer-ID rule."""
        out = []
        for a, b in zip(self.standings, self.standings[1:]):
            if (a.total_points, a.wins, a.sum_of_finish_positions, a.best_fastest_lap) == \
                    (b.total_points, b.wins, b.sum_of_finish_positions, b.best_fastest_lap):
                out.append((a.racer_id, b.racer_id))
        return out
