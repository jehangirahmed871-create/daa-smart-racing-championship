"""Small geometry / structure helpers for the track generator.

bridges()      Tarjan's bridge-finding DFS (iterative), O(V+E).  A bridge is
               a road whose removal disconnects the (undirected) road network;
               the generator never puts obstacles on bridges and never makes
               them one-way, because a closure or a wrong direction there would
               cut the circuit in two.
crosses()      proper segment intersection, used to keep generated roads planar
               (no two roads cross without a junction).
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Sequence, Set, Tuple

Point = Tuple[float, float]


def dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _orient(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def crosses(p1: Point, p2: Point, q1: Point, q2: Point, eps: float = 1e-9) -> bool:
    """True if segments p1p2 and q1q2 cross at an interior point.
    Segments that only share an endpoint do NOT count as crossing."""
    if p1 in (q1, q2) or p2 in (q1, q2):
        return False
    d1 = _orient(q1, q2, p1)
    d2 = _orient(q1, q2, p2)
    d3 = _orient(p1, p2, q1)
    d4 = _orient(p1, p2, q2)
    return ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and \
           ((d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps))


def bridges(vertices: Iterable[int], edges: Sequence[Tuple[int, int, int]]) -> Set[int]:
    """Edge ids that are bridges of the undirected multigraph.

    edges = [(edge_id, u, v)].  Iterative Tarjan low-link DFS: a tree edge
    (p, u) is a bridge iff low[u] > disc[p].  Parallel roads are handled by
    skipping only the EDGE ID we arrived on, not the parent vertex."""
    adj: Dict[int, List[Tuple[int, int]]] = {v: [] for v in vertices}
    for eid, u, v in edges:
        adj[u].append((v, eid))
        adj[v].append((u, eid))
    disc: Dict[int, int] = {}
    low: Dict[int, int] = {}
    out: Set[int] = set()
    clock = 0
    for root in adj:
        if root in disc:
            continue
        disc[root] = low[root] = clock
        clock += 1
        stack = [(root, -1, iter(adj[root]))]
        while stack:
            u, via, it = stack[-1]
            pushed = False
            for w, eid in it:
                if eid == via:
                    continue
                if w not in disc:
                    disc[w] = low[w] = clock
                    clock += 1
                    stack.append((w, eid, iter(adj[w])))
                    pushed = True
                    break
                low[u] = min(low[u], disc[w])
            if pushed:
                continue
            stack.pop()
            if stack:
                p = stack[-1][0]
                low[p] = min(low[p], low[u])
                if low[u] > disc[p]:
                    out.add(via)
    return out


def hop_distances(vertices: Iterable[int], edges: Iterable[Tuple[int, int]]) -> Dict[int, Dict[int, int]]:
    """All-pairs hop counts on the undirected structure (BFS from each vertex).
    O(V(V+E)); fine for circuit-sized graphs (tens of vertices)."""
    vs = list(vertices)
    adj: Dict[int, List[int]] = {v: [] for v in vs}
    for u, v in edges:
        adj[u].append(v)
        adj[v].append(u)
    out = {}
    for s in vs:
        d = {s: 0}
        q = [s]
        for u in q:
            for w in adj[u]:
                if w not in d:
                    d[w] = d[u] + 1
                    q.append(w)
        out[s] = d
    return out
