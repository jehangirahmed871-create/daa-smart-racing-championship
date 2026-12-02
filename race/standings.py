"""Adapt the race engine's live progress to the shared championship records."""
from dataclasses import replace
from itertools import chain

from championship.scoring import DNF, FINISHED, RUNNING, RaceResult, compute_standings, points_for
from race.clock import timestamp


def classify(race_id, grid):
    rows = []
    for place, car in enumerate(grid.race_order(), 1):
        status = car.result.status if car.result else RUNNING
        rows.append(RaceResult(
            race_id=race_id, racer_id=car.id, finish_position=place, status=status,
            finish_time=car.result.elapsed if status == FINISHED else None,
            fastest_lap=timestamp(min(car.lap_times)) if car.lap_times else None,
            bonus_points=0, points_awarded=points_for(place, finished=status != DNF)))
    return tuple(rows)


class Championship:
    def __init__(self):
        self.entries = {}  # Confirmed totals by racer ID
        self.rounds = {}   # Race ID -> immutable classified results

    def _standings(self, rows, grid):
        results = chain.from_iterable((*self.rounds.values(), rows))
        return compute_standings(results, racers=(car.id for car in grid.cars))

    def project(self, race_id, grid):
        """Return standings including this race's provisional classification."""
        if race_id in self.rounds:
            return self.entries.values()
        if not grid.has_progress:
            return self._standings((), grid)
        # Score the projection as though the running drivers finished in their
        # current positions, including a provisional win for the current leader.
        rows = (replace(row, status=FINISHED) if row.status == RUNNING else row
                for row in classify(race_id, grid))
        return self._standings(rows, grid)

    def record(self, race_id, grid):
        """Settle a completed race once. Replaying the same result is idempotent."""
        if not grid.complete:
            raise ValueError("The race is still in progress")
        rows = classify(race_id, grid)
        if race_id in self.rounds:
            if self.rounds[race_id] != rows:
                raise ValueError(f"Race {race_id} already has different results")
            return self.rounds[race_id]
        self.entries = {entry.racer_id: entry for entry in self._standings(rows, grid)}
        self.rounds[race_id] = rows
        return rows
