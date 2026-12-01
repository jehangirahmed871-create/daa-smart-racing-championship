"""Championship scoring and live top-k shared by racing and dashboard callers."""
from dataclasses import dataclass
from math import inf

from common.heap import MinHeap
from race.clock import timestamp


POINTS = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)


@dataclass(frozen=True)
class ChampionshipEntry:
    racer_id: int
    total_points: int = 0
    wins: int = 0
    sum_of_finish_positions: int = 0
    best_fastest_lap: float = inf  # No completed lap yet. Lower times rank first.


def ranking_key(entry):
    """Larger keys rank higher. The unique racer ID resolves the final tie."""
    return (entry.total_points, entry.wins, -entry.sum_of_finish_positions,
            -entry.best_fastest_lap, -entry.racer_id)


def top_k(entries, k):
    """Return the best k entries in championship order from a single pass."""
    if type(k) is not int or k < 0:
        raise ValueError("k must be a nonnegative integer")
    if k == 0:
        return []
    heap = MinHeap()  # The weakest retained racer is at the root.
    for index, entry in enumerate(entries):
        candidate = (ranking_key(entry), -index, entry)
        if len(heap) < k:
            heap.push(candidate)
        elif candidate > heap.peek():
            heap.pop()
            heap.push(candidate)
    leaders = []
    while heap:
        leaders.append(heap.pop()[2])
    leaders.reverse()
    return leaders


@dataclass(frozen=True)
class RoundResult:
    race_id: int
    racer_id: int
    finish_position: int
    status: str
    finish_time: float | None
    fastest_lap: float | None
    bonus_points: int
    points_awarded: int


def classify(race_id, grid):
    rows = []
    for place, car in enumerate(grid.race_order(), 1):
        status = car.result.status if car.result else "racing"
        points = POINTS[place - 1] if status != "DNF" and place <= len(POINTS) else 0
        rows.append(RoundResult(
            race_id, car.id, place, status,
            car.result.elapsed if status == "finished" else None,
            timestamp(min(car.lap_times)) if car.lap_times else None, 0, points))
    return tuple(rows)


class Championship:
    def __init__(self):
        self.entries = {}  # Confirmed totals by racer ID
        self.rounds = {}   # Race ID -> immutable classified results

    def _with_round(self, rows):
        entries = self.entries.copy()
        for row in rows:
            prior = entries.get(row.racer_id, ChampionshipEntry(row.racer_id))
            best = prior.best_fastest_lap
            if row.fastest_lap is not None:
                best = min(best, row.fastest_lap)
            entries[row.racer_id] = ChampionshipEntry(
                row.racer_id, prior.total_points + row.points_awarded,
                prior.wins + int(row.finish_position == 1 and row.status != "DNF"),
                prior.sum_of_finish_positions + row.finish_position, best)
        return entries

    def project(self, race_id, grid):
        """Return standings including this race's provisional classification."""
        if race_id in self.rounds:
            return self.entries.values()
        if all(not car.checkpoint_index and not car.lap_times and car.result is None for car in grid.cars):
            # At the starting line show the points brought into this round.
            entries = self.entries.copy()
            for car in grid.cars:
                entries.setdefault(car.id, ChampionshipEntry(car.id))
            return entries.values()
        return self._with_round(classify(race_id, grid)).values()

    def record(self, race_id, grid):
        """Settle a completed race once. Replaying the same result is idempotent."""
        if not grid.complete:
            raise ValueError("The race is still in progress")
        rows = classify(race_id, grid)
        if race_id in self.rounds:
            if self.rounds[race_id] != rows:
                raise ValueError(f"Race {race_id} already has different results")
            return self.rounds[race_id]
        self.entries = self._with_round(rows)
        self.rounds[race_id] = rows
        return rows
