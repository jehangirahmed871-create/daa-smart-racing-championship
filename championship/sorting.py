"""Act 5 - championship ranking: Merge Sort, Quick Sort and Heap Sort.

All three sort a list of championship entries with the SAME counted
Comparator (championship/comparator.py).  None of them mutates its input; each
returns a new list (Heap Sort and Quick Sort work in place on a copy).

Each sort is written once as a generator `*_steps(items, cmp, emit)` that
yields one dict per step for the Algorithm Lab; the plain function runs the
same generator with emit=False (no step objects are built, so timing in
Experiment 5 is not distorted).

            time (best/avg/worst)          extra space   stable
  Merge     n log n / n log n / n log n    O(n)          yes   (primary ranking)
  Quick     n log n / n log n / n^2        O(log n)      no    (alternative)
  Heap      n log n / n log n / n log n    O(1)          no    (third method)

Because the comparator is a TOTAL order (racer ID is unique) stability never
changes the result: all three must return identical rankings.

Step ops (Lab):
  merge  split(lo, hi) | compare(i, j) | write(k, value) | merged(lo, hi)
  quick  pivot(lo, hi, index) | compare(i, pivot) | swap(i, j) | partitioned(lt, gt)
  heap   compare(i, j) | swap(i, j) | heapified | extract(end)
Every step carries "array": a snapshot of racer IDs when emit=True.
"""
from __future__ import annotations

from time import perf_counter
from typing import Any, Callable, List, Optional, Sequence

from championship.comparator import Comparator, resolve
from common.steps import run_to_completion


def _ids(a):
    out = []
    for e in a:
        rid = getattr(e, "racer_id", None)
        if rid is None and isinstance(e, dict):
            rid = e.get("racer_id", e.get("racerId", e.get("id")))
        out.append(rid)
    return out


class SortResult(list):
    """The sorted list, plus .stats (comparisons, time) and .method."""
    method: str = ""
    stats: dict = {}


def _finish(method, out, cmp, t0):
    res = SortResult(out)
    res.method = method
    res.stats = {**cmp.stats(), "timeMs": (perf_counter() - t0) * 1000.0}
    return res


# =========================================================================
# Merge Sort (primary ranking) - top-down, stable, one shared buffer
# =========================================================================
def merge_sort_steps(items: Sequence[Any], cmp: Optional[Comparator] = None,
                     emit: bool = True):
    """Top-down merge sort.  Recursion depth is only log2(n), so plain
    recursion is safe; one auxiliary buffer of size n is reused by every merge.
    Ties (compare == 0) take the LEFT element first, which makes it stable."""
    cmp = resolve(cmp)
    t0 = perf_counter()
    a = list(items)
    buf = [None] * len(a)

    def sort(lo, hi):                       # sorts a[lo:hi]
        if hi - lo <= 1:
            return
        mid = (lo + hi) // 2
        if emit:
            yield {"op": "split", "lo": lo, "mid": mid, "hi": hi, "array": _ids(a)}
        yield from sort(lo, mid)
        yield from sort(mid, hi)
        i, j, k = lo, mid, lo
        while i < mid and j < hi:
            c = cmp.compare(a[j], a[i])
            if emit:
                yield {"op": "compare", "i": i, "j": j, "array": _ids(a)}
            if c < 0:                       # right strictly ahead -> take right
                buf[k] = a[j]
                j += 1
            else:                           # left first on ties -> stable
                buf[k] = a[i]
                i += 1
            k += 1
        while i < mid:
            buf[k] = a[i]
            i += 1
            k += 1
        while j < hi:
            buf[k] = a[j]
            j += 1
            k += 1
        a[lo:hi] = buf[lo:hi]
        if emit:
            yield {"op": "merged", "lo": lo, "hi": hi, "array": _ids(a)}

    yield from sort(0, len(a))
    return _finish("merge", a, cmp, t0)


def merge_sort(items, cmp: Optional[Comparator] = None) -> SortResult:
    return run_to_completion(merge_sort_steps(items, cmp, emit=False))


# =========================================================================
# Quick Sort (alternative ranking) - middle-element pivot, 3-way partition
# =========================================================================
PIVOT_RULES = ("middle", "median3", "first")


def _choose_pivot(a, lo, hi, cmp, rule):
    """Pivot index in a[lo..hi] (inclusive).

    middle (default): the element at (lo+hi)//2.  Standings are often already
    (nearly) in order - the previous race's ranking - and the middle element
    then splits them evenly.  Measured in Experiment 5:
      median3  median of a[lo], a[mid], a[hi]; as good on random input, but the
               3-way partition's swaps toward the end turn sorted input into
               'organ-pipe' runs that defeat it (about 4.7 n log n comparisons
               at n = 6400, growing faster than n log n)
      first    O(n^2) on reverse-sorted input (n(n-1)/2 comparisons)
    Both are kept only so the experiment can show these effects."""
    if rule == "first":
        return lo
    mid = (lo + hi) // 2
    if rule == "middle" or hi - lo < 2:
        return mid
    x, y, z = lo, mid, hi
    if cmp.compare(a[y], a[x]) < 0:
        x, y = y, x
    if cmp.compare(a[z], a[y]) < 0:
        y = z
        if cmp.compare(a[y], a[x]) < 0:
            y = x
    return y


def quick_sort_steps(items: Sequence[Any], cmp: Optional[Comparator] = None,
                     emit: bool = True, pivot: str = "middle"):
    """Quick sort with Dijkstra's three-way partition (< pivot | == pivot | > pivot).

    The three-way partition keeps every element equal to the pivot out of both
    recursive calls.  Under our total order only the pivot itself is 'equal',
    so it behaves like a two-way partition on standings; it matters for
    generic keys with real duplicates.  An explicit stack replaces recursion
    and the SMALLER side is processed first, so the stack holds O(log n)
    ranges even when the partitions are unbalanced."""
    if pivot not in PIVOT_RULES:
        raise ValueError(f"pivot must be one of {PIVOT_RULES}")
    cmp = resolve(cmp)
    t0 = perf_counter()
    a = list(items)
    stack = [(0, len(a) - 1)]
    while stack:
        lo, hi = stack.pop()
        if lo >= hi:
            continue
        p = _choose_pivot(a, lo, hi, cmp, pivot)
        a[lo], a[p] = a[p], a[lo]
        pv = a[lo]
        if emit:
            yield {"op": "pivot", "lo": lo, "hi": hi, "index": lo, "array": _ids(a)}
        lt, i, gt = lo, lo + 1, hi          # a[lo:lt] < pv, a[lt:i] == pv, a[gt+1:hi+1] > pv
        while i <= gt:
            c = cmp.compare(a[i], pv)
            if emit:
                yield {"op": "compare", "i": i, "pivot": lt, "array": _ids(a)}
            if c < 0:
                a[lt], a[i] = a[i], a[lt]
                if emit:
                    yield {"op": "swap", "i": lt, "j": i, "array": _ids(a)}
                lt += 1
                i += 1
            elif c > 0:
                a[i], a[gt] = a[gt], a[i]
                if emit:
                    yield {"op": "swap", "i": i, "j": gt, "array": _ids(a)}
                gt -= 1
            else:
                i += 1
        if emit:
            yield {"op": "partitioned", "lt": lt, "gt": gt, "array": _ids(a)}
        left, right = (lo, lt - 1), (gt + 1, hi)
        # push the larger range first so the smaller one is handled next
        if left[1] - left[0] > right[1] - right[0]:
            stack.append(left)
            stack.append(right)
        else:
            stack.append(right)
            stack.append(left)
    return _finish("quick", a, cmp, t0)


def quick_sort(items, cmp: Optional[Comparator] = None, pivot: str = "middle") -> SortResult:
    return run_to_completion(quick_sort_steps(items, cmp, emit=False, pivot=pivot))


# =========================================================================
# Heap Sort (third ranking) - in place, bottom-up heapify
# =========================================================================
def heap_sort_steps(items: Sequence[Any], cmp: Optional[Comparator] = None,
                    emit: bool = True):
    """Heap sort.  Builds a heap whose ROOT is the entry that ranks LAST
    (a 'max-heap' on the ascending ranking), in O(n) bottom-up, then swaps the
    root to the end n-1 times, each followed by an O(log n) sift-down.  The
    result is in ranking order (leader first).  In place, O(1) extra space."""
    cmp = resolve(cmp)
    t0 = perf_counter()
    a = list(items)
    n = len(a)

    def sift_down(i, end):
        while True:
            c = 2 * i + 1
            if c >= end:
                return
            r = c + 1
            if r < end:
                if emit:
                    yield {"op": "compare", "i": c, "j": r, "array": _ids(a)}
                if cmp.compare(a[r], a[c]) > 0:     # r ranks later -> bigger
                    c = r
            if emit:
                yield {"op": "compare", "i": i, "j": c, "array": _ids(a)}
            if cmp.compare(a[c], a[i]) > 0:
                a[i], a[c] = a[c], a[i]
                if emit:
                    yield {"op": "swap", "i": i, "j": c, "array": _ids(a)}
                i = c
            else:
                return

    for i in range(n // 2 - 1, -1, -1):
        yield from sift_down(i, n)
    if emit:
        yield {"op": "heapified", "array": _ids(a)}
    for end in range(n - 1, 0, -1):
        a[0], a[end] = a[end], a[0]
        if emit:
            yield {"op": "extract", "end": end, "array": _ids(a)}
        yield from sift_down(0, end)
    return _finish("heap", a, cmp, t0)


def heap_sort(items, cmp: Optional[Comparator] = None) -> SortResult:
    return run_to_completion(heap_sort_steps(items, cmp, emit=False))


SORTS: dict = {"merge": merge_sort, "quick": quick_sort, "heap": heap_sort}
SORT_STEPS: dict = {"merge": merge_sort_steps, "quick": quick_sort_steps,
                    "heap": heap_sort_steps}


def rank(items, method: str = "merge", cmp: Optional[Comparator] = None) -> SortResult:
    """Rank championship entries with the chosen method (default: Merge Sort)."""
    try:
        fn = SORTS[method]
    except KeyError:
        raise ValueError(f"unknown sort method {method!r}; use {sorted(SORTS)}") from None
    return fn(items, cmp)
