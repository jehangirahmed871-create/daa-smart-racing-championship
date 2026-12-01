"""Championship scoring (Section 4.6) and the RaceResult / ChampionshipEntry records.

Frozen rules (decided BEFORE testing, state them in the report):
  * Points by finishing position, full table for up to 10 racers:
        25 18 15 12 10 8 6 4 2 1     (11th and lower: 0)
  * Racers who did not finish (DNF, or still running at the time limit) are
    still CLASSIFIED - after every finisher, by laps completed, checkpoints
    completed, elapsed time, then racer ID (Section 4.2 rule 8) - but they
    receive 0 points.  Their classified position still counts in the
    'sum of finishing positions' tie-breaker.
  * Bonus points: NONE by default (FASTEST_LAP_BONUS = 0), which matches the
    Racing Screen.  If the team enables it, +FASTEST_LAP_BONUS goes to the
    FINISHER with the fastest lap of the race (equal laps: lower racer ID).
  * A win = classified 1st AND finished.
  * Finishers are ordered by finish time; exact ties by lower racer ID.

compute_standings() folds any number of races into ChampionshipEntry rows;
the ranking itself is done by championship.sorting with the common comparator.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence

POINTS_TABLE = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)
FASTEST_LAP_BONUS = 0          # frozen rule: no bonus (see module docstring)
FINISHED = "finished"
DNF = "DNF"
RUNNING = "running"            # still on track when the time limit expired


def points_for(position: int, finished: bool = True) -> int:
    if not finished or position < 1 or position > len(POINTS_TABLE):
        return 0
    return POINTS_TABLE[position - 1]


@dataclass(frozen=True)
class RaceOutcome:
    """What the race engine reports for one racer (input to classify())."""
    racer_id: int
    status: str = FINISHED            # finished | DNF | running
    finish_time: Optional[float] = None
    laps_completed: int = 0
    checkpoints_completed: int = 0
    elapsed: float = 0.0
    fastest_lap: Optional[float] = None


@dataclass(frozen=True)
class RaceResult:
    """Section 3.2 record: raceId, racerId, finishPosition, finishTime,
    fastestLap, bonusPoints, pointsAwarded (+ status for DNF display)."""
    race_id: int
    racer_id: int
    finish_position: int
    finish_time: Optional[float]
    fastest_lap: Optional[float]
    bonus_points: int
    points_awarded: int
    status: str = FINISHED


@dataclass
class ChampionshipEntry:
    """Section 3.2 record: racerId, totalPoints, wins, sumOfFinishPositions,
    bestFastestLap.  best_fastest_lap = None means no completed lap yet."""
    racer_id: int
    total_points: int = 0
    wins: int = 0
    sum_of_finish_positions: int = 0
    best_fastest_lap: Optional[float] = None
    races: int = 0
    name: str = ""


def _finish_key(o: RaceOutcome):
    if o.status == FINISHED:
        t = o.finish_time if o.finish_time is not None else o.elapsed
        return (0, t, 0, 0, o.racer_id)
    return (1, -o.laps_completed, -o.checkpoints_completed, o.elapsed, o.racer_id)


def classify(race_id: int, outcomes: Sequence[RaceOutcome],
             fastest_lap_bonus: int = FASTEST_LAP_BONUS) -> List[RaceResult]:
    """Finishing order + points for one race (rules 7 and 8 of Section 4.2)."""
    ids = [o.racer_id for o in outcomes]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate racer id in race outcomes")
    order = sorted(outcomes, key=_finish_key)
    bonus_to = None
    if fastest_lap_bonus:
        laps = [(o.fastest_lap, o.racer_id) for o in order
                if o.status == FINISHED and o.fastest_lap is not None]
        if laps:
            bonus_to = min(laps)[1]
    out = []
    for pos, o in enumerate(order, 1):
        fin = o.status == FINISHED
        bonus = fastest_lap_bonus if o.racer_id == bonus_to else 0
        out.append(RaceResult(race_id, o.racer_id, pos,
                              o.finish_time if fin else None, o.fastest_lap,
                              bonus, points_for(pos, fin) + bonus, o.status))
    return out


def from_round_rows(rows: Iterable[Any], fastest_lap_bonus: int = FASTEST_LAP_BONUS
                    ) -> List[RaceResult]:
    """Adapter for already-classified rows from the race engine (Member 2's
    race.standings.RoundResult has race_id, racer_id, finish_position, status,
    finish_time, fastest_lap).  Points are RE-DERIVED from our table so the
    dashboard and the Racing Screen can never disagree."""
    rows = sorted(rows, key=lambda r: r.finish_position)
    bonus_to = None
    if fastest_lap_bonus:
        laps = [(r.fastest_lap, r.racer_id) for r in rows
                if r.status == FINISHED and r.fastest_lap is not None]
        bonus_to = min(laps)[1] if laps else None
    out = []
    for r in rows:
        fin = r.status == FINISHED
        bonus = fastest_lap_bonus if r.racer_id == bonus_to else 0
        out.append(RaceResult(r.race_id, r.racer_id, r.finish_position,
                              r.finish_time if fin else None, r.fastest_lap, bonus,
                              points_for(r.finish_position, fin) + bonus,
                              FINISHED if fin else r.status))
    return out


def compute_standings(results: Iterable[RaceResult],
                      names: Optional[Dict[int, str]] = None,
                      racers: Iterable[int] = ()) -> List[ChampionshipEntry]:
    """Fold race results into one ChampionshipEntry per racer (unsorted).
    `racers` lists ids that must appear even with no result yet (0 points)."""
    names = names or {}
    table: Dict[int, ChampionshipEntry] = {}
    for rid in racers:
        table[rid] = ChampionshipEntry(rid, name=names.get(rid, ""))
    for r in results:
        e = table.get(r.racer_id)
        if e is None:
            e = table[r.racer_id] = ChampionshipEntry(r.racer_id, name=names.get(r.racer_id, ""))
        e.total_points += r.points_awarded
        e.sum_of_finish_positions += r.finish_position
        e.races += 1
        if r.finish_position == 1 and r.status == FINISHED:
            e.wins += 1
        if r.fastest_lap is not None and (e.best_fastest_lap is None
                                          or r.fastest_lap < e.best_fastest_lap):
            e.best_fastest_lap = r.fastest_lap
    return list(table.values())


class Season:
    """A championship: an ordered list of races and their results."""

    def __init__(self, names: Optional[Dict[int, str]] = None, name: str = "Season"):
        self.name = name
        self.names: Dict[int, str] = dict(names or {})
        self.races: Dict[int, List[RaceResult]] = {}
        self.circuits: Dict[int, str] = {}

    def record(self, race_id: int, results: Sequence[RaceResult], circuit: str = "") -> None:
        if race_id in self.races and list(self.races[race_id]) != list(results):
            raise ValueError(f"race {race_id} already recorded with different results")
        self.races[race_id] = list(results)
        if circuit:
            self.circuits[race_id] = circuit

    def record_outcomes(self, race_id: int, outcomes: Sequence[RaceOutcome],
                        circuit: str = "") -> List[RaceResult]:
        res = classify(race_id, outcomes)
        self.record(race_id, res, circuit)
        return res

    @property
    def all_results(self) -> List[RaceResult]:
        return [r for rid in sorted(self.races) for r in self.races[rid]]

    def entries(self) -> List[ChampionshipEntry]:
        return compute_standings(self.all_results, self.names, self.names.keys())

    def last_race(self):
        if not self.races:
            return None, []
        rid = max(self.races)
        return rid, self.races[rid]

    def name_of(self, racer_id: int) -> str:
        return self.names.get(racer_id) or f"Racer {racer_id}"
