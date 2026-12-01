"""Act 4 - undirected MST backbone with KRUSKAL (Section 5.4).

Kruskal: sort candidate roads by length, scan them in that order and keep a
road iff its endpoints are in different union-find sets.

  sorting      O(E log E)   (our own Merge Sort is not reused here because
                             the key is a plain number; Python's sort is used
                             and stated in the report)
  union-find   path compression + union by rank: ~O(alpha(V)) per operation
  total        O(E log E)

If the candidate graph is DISCONNECTED the result is a minimum spanning
FOREST (one tree per component, V - c edges).  MSTResult.is_tree tells the
caller; the generator rejects such candidates instead of pretending a forest
is a spanning tree.

Each candidate edge is a tuple (u, v, weight[, payload]).  Ties in weight are
broken by (u, v) so the backbone is deterministic.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Hashable, Iterable, List, Sequence, Tuple

from common.steps import run_to_completion


class UnionFind:
    def __init__(self, items: Iterable[Hashable] = ()):
        self.parent: Dict[Hashable, Hashable] = {}
        self.rank: Dict[Hashable, int] = {}
        self.finds = 0
        self.unions = 0
        self.sets = 0
        for x in items:
            self.add(x)

    def add(self, x) -> None:
        if x not in self.parent:
            self.parent[x] = x
            self.rank[x] = 0
            self.sets += 1

    def find(self, x):
        self.finds += 1
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:            # path compression
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self.rank[ra] < self.rank[rb]:        # union by rank
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1
        self.unions += 1
        self.sets -= 1
        return True


@dataclass
class MSTResult:
    edges: List[tuple]            # chosen candidate tuples, in acceptance order
    rejected: List[tuple]         # candidates that would have closed a cycle
    total_weight: float
    components: int               # 1 = spanning tree, >1 = spanning forest
    vertices: int
    finds: int
    unions: int

    @property
    def is_tree(self) -> bool:
        return self.components == 1

    @property
    def kind(self) -> str:
        return "spanning tree" if self.is_tree else f"spanning forest ({self.components} trees)"


def kruskal_steps(vertices: Sequence[Hashable], candidates: Sequence[tuple],
                  emit: bool = True):
    """Kruskal's algorithm.  Steps (Algorithm Lab):
        sorted(count) | consider(u, v, w) | accept(u, v, w) | reject(u, v, w)
    (plus "id" = the candidate's 4th field, e.g. the circuit edge id, if given)
    Returns MSTResult."""
    uf = UnionFind(vertices)
    for c in candidates:
        if c[0] not in uf.parent or c[1] not in uf.parent:
            raise ValueError(f"candidate edge {c[:2]} uses an unknown vertex")
        if c[2] < 0:
            raise ValueError("candidate weights must be non-negative")
    order = sorted(candidates, key=lambda c: (c[2], min(c[0], c[1]), max(c[0], c[1])))
    if emit:
        yield {"op": "sorted", "count": len(order)}
    chosen, rejected = [], []
    total = 0.0
    target = len(uf.parent) - 1
    for c in order:
        u, v, w = c[0], c[1], c[2]
        tag = {"id": c[3]} if len(c) > 3 else {}
        if emit:
            yield {"op": "consider", "u": u, "v": v, "w": w, **tag}
        if uf.union(u, v):
            chosen.append(c)
            total += w
            if emit:
                yield {"op": "accept", "u": u, "v": v, "w": w, **tag}
            if len(chosen) == target:          # a spanning tree is complete
                break
        else:
            rejected.append(c)
            if emit:
                yield {"op": "reject", "u": u, "v": v, "w": w, **tag}
    return MSTResult(chosen, rejected, total, uf.sets, len(uf.parent), uf.finds, uf.unions)


def kruskal(vertices, candidates) -> MSTResult:
    return run_to_completion(kruskal_steps(vertices, candidates, emit=False))


def graph_mst_steps(graph, emit: bool = True):
    """Kruskal on a circuit's undirected view (weight = distance).  Used by the
    Algorithm Lab on the CURRENT track; one-way roads are treated as plain
    connections because the backbone is undirected by definition."""
    cands = [(e.frm, e.to, e.distance, e.id) for e in graph.edges.values()]
    return (yield from kruskal_steps(list(graph.vertices), cands, emit))
