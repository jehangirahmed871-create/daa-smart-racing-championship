"""Top-k retrieval with a priority queue (Act 5, Challenge 3 support).

top_k(entries, k)           size-k heap, O(n log k) time, O(k) extra space.
                            The heap ROOT is the WEAKEST of the k leaders kept
                            so far; a new entry replaces it only if it ranks
                            ahead of it.  Uses the shared counted MinHeap
                            (common/heap.py) through a comparator wrapper.
top_k_heapify(entries, k)   heapify all n in O(n), then k extractions,
                            O(n + k log n) - better when k is close to n.

Both use the common Comparator, so top_k(entries, k) == rank(entries)[:k]
exactly (tested), including racer-ID tie-breaks.
"""
from __future__ import annotations

from time import perf_counter
from typing import Any, List, Optional, Sequence

from championship.comparator import Comparator, resolve
from common.heap import MinHeap


class _Worst:
    """Heap item: 'smaller' = ranks LATER, so the min-heap root is the weakest."""
    __slots__ = ("entry", "cmp")

    def __init__(self, entry, cmp):
        self.entry = entry
        self.cmp = cmp

    def __lt__(self, other: "_Worst") -> bool:
        return self.cmp.compare(self.entry, other.entry) > 0


class _Best:
    """Heap item: 'smaller' = ranks EARLIER, so the min-heap root is the leader."""
    __slots__ = ("entry", "cmp")

    def __init__(self, entry, cmp):
        self.entry = entry
        self.cmp = cmp

    def __lt__(self, other: "_Best") -> bool:
        return self.cmp.compare(self.entry, other.entry) < 0


class TopKResult(list):
    stats: dict = {}
    method: str = ""


def _check_k(k):
    if isinstance(k, bool) or not isinstance(k, int) or k < 0:
        raise ValueError("k must be a non-negative integer")


def top_k_steps(entries: Sequence[Any], k: int, cmp: Optional[Comparator] = None,
                emit: bool = True):
    """Size-k heap.  Steps: push | replace | skip | extract (Algorithm Lab)."""
    _check_k(k)
    cmp = resolve(cmp)
    t0 = perf_counter()
    heap = MinHeap()
    if k > 0:
        for idx, e in enumerate(entries):
            if len(heap) < k:
                heap.push(_Worst(e, cmp))
                if emit:
                    yield {"op": "push", "index": idx, "racer": _rid(e), "size": len(heap)}
            elif cmp.compare(e, heap.peek().entry) < 0:     # e beats the weakest leader
                out = heap.pop()
                heap.push(_Worst(e, cmp))
                if emit:
                    yield {"op": "replace", "index": idx, "racer": _rid(e),
                           "evicted": _rid(out.entry)}
            elif emit:
                yield {"op": "skip", "index": idx, "racer": _rid(e)}
    leaders: List[Any] = []
    while heap:
        leaders.append(heap.pop().entry)       # weakest first
        if emit:
            yield {"op": "extract", "racer": _rid(leaders[-1])}
    leaders.reverse()
    res = TopKResult(leaders)
    res.method = "size-k heap"
    res.stats = {**cmp.stats(), "heapOps": heap.ops, "timeMs": (perf_counter() - t0) * 1000.0}
    return res


def top_k(entries, k: int, cmp: Optional[Comparator] = None) -> TopKResult:
    gen = top_k_steps(entries, k, cmp, emit=False)
    try:
        while True:
            next(gen)
    except StopIteration as stop:
        return stop.value


def top_k_heapify(entries, k: int, cmp: Optional[Comparator] = None) -> TopKResult:
    """Floyd heapify of all n entries (leader at root), then k pops."""
    _check_k(k)
    cmp = resolve(cmp)
    t0 = perf_counter()
    items = [_Best(e, cmp) for e in entries]
    n = len(items)
    # bottom-up heapify, O(n) comparisons
    for i in range(n // 2 - 1, -1, -1):
        _sift_down(items, i, n)
    out = []
    end = n
    pops = 0
    while end > 0 and len(out) < k:
        out.append(items[0].entry)
        end -= 1
        items[0] = items[end]
        _sift_down(items, 0, end)
        pops += 1
    res = TopKResult(out)
    res.method = "heapify + k pops"
    res.stats = {**cmp.stats(), "heapOps": pops, "timeMs": (perf_counter() - t0) * 1000.0}
    return res


def _sift_down(a, i, end):
    while True:
        c = 2 * i + 1
        if c >= end:
            return
        r = c + 1
        if r < end and a[r] < a[c]:
            c = r
        if a[c] < a[i]:
            a[i], a[c] = a[c], a[i]
            i = c
        else:
            return


def _rid(e):
    rid = getattr(e, "racer_id", None)
    if rid is None and isinstance(e, dict):
        rid = e.get("racer_id", e.get("racerId", e.get("id")))
    return rid
