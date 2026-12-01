"""The ONE championship total order (Section 4.6), used by every sort and top-k.

Entry A ranks ahead of entry B when, comparing in this order,
  1. A has MORE championship points
  2. A has MORE race wins
  3. A has a LOWER sum of finishing positions
  4. A has a LOWER best fastest-lap time   (no lap yet = +infinity = worst)
  5. A has a LOWER racer ID                (unique, so the order is total)

compare(a, b) < 0  means  a ranks AHEAD of b (a comes first in the standings).
Because racer IDs are unique, compare(a, b) == 0 only when a and b are the same
racer, so every correct sorting method must produce exactly the same ranking.

Merge Sort, Quick Sort, Heap Sort, the size-k heap and the dashboard all call
`Comparator.compare`; the counter is how Experiment 5 measures comparisons.
`ranking_key` is the equivalent ascending tuple key (used only by tests and as
an independent oracle - it must agree with compare() on every pair).
"""
from __future__ import annotations

import math
from typing import Any, Optional

INF = math.inf


def _get(entry: Any, *names: str, default=None):
    """Read a field from a dataclass/object or a dict, trying several names
    (snake_case for our records, camelCase for the spec / JSON names)."""
    for n in names:
        if isinstance(entry, dict):
            if n in entry:
                return entry[n]
        elif hasattr(entry, n):
            return getattr(entry, n)
    return default


def fields(entry: Any):
    """(points, wins, sumOfPositions, bestFastestLap, racerId) of an entry."""
    try:                                   # fast path: ChampionshipEntry-like object
        b = entry.best_fastest_lap
        return (entry.total_points, entry.wins, entry.sum_of_finish_positions,
                INF if b is None else b, entry.racer_id)
    except AttributeError:
        pass
    points = _get(entry, "total_points", "totalPoints", "points", default=0)
    wins = _get(entry, "wins", default=0)
    sum_pos = _get(entry, "sum_of_finish_positions", "sumOfFinishPositions",
                   "sum_positions", default=0)
    best = _get(entry, "best_fastest_lap", "bestFastestLap", default=None)
    best = INF if best is None else best
    rid = _get(entry, "racer_id", "racerId", "id")
    if rid is None:
        raise ValueError(f"championship entry has no racer id: {entry!r}")
    return points, wins, sum_pos, best, rid


def ranking_key(entry: Any):
    """Ascending sort key equivalent to compare(): smaller key = higher rank."""
    p, w, s, b, r = fields(entry)
    return (-p, -w, s, b, r)


def compare_entries(a: Any, b: Any) -> int:
    """Uncounted comparison. <0: a ahead of b, >0: b ahead of a, 0: same racer."""
    pa, wa, sa, ba, ra = fields(a)
    pb, wb, sb, bb, rb = fields(b)
    if pa != pb:
        return -1 if pa > pb else 1        # more points first
    if wa != wb:
        return -1 if wa > wb else 1        # more wins first
    if sa != sb:
        return -1 if sa < sb else 1        # lower position sum first
    if ba != bb:
        return -1 if ba < bb else 1        # faster best lap first
    if ra != rb:
        return -1 if ra < rb else 1        # lower racer id first
    return 0


class Comparator:
    """Counting wrapper around compare_entries.

    comparisons  number of entry-vs-entry comparisons made (Experiment 5 metric)
    depth        field comparisons needed to decide them (1..5 each); duplicate
                 heavy inputs need more fields per comparison
    tie_breaks   comparisons decided only by the final racer-ID rule
    """

    def __init__(self):
        self.comparisons = 0
        self.depth = 0
        self.tie_breaks = 0

    def reset(self) -> None:
        self.comparisons = self.depth = self.tie_breaks = 0

    def compare(self, a: Any, b: Any) -> int:
        self.comparisons += 1
        fa, fb = fields(a), fields(b)
        for i in range(5):
            if fa[i] != fb[i]:
                self.depth += i + 1
                if i == 4:
                    self.tie_breaks += 1
                if i < 2:                       # points, wins: larger first
                    return -1 if fa[i] > fb[i] else 1
                return -1 if fa[i] < fb[i] else 1
        self.depth += 5
        return 0

    __call__ = compare

    def stats(self) -> dict:
        return {"comparisons": self.comparisons, "fieldDepth": self.depth,
                "tieBreaks": self.tie_breaks}


def resolve(cmp: Optional[Comparator]) -> Comparator:
    return cmp if cmp is not None else Comparator()
