"""Algorithm Lab logic (no pygame, unit-testable).

The Lab steps through the SAME generator functions that gameplay runs to
completion with emit=False.  Nothing here re-implements an algorithm:

  Member 1  nav.bfsSteps / dfsSteps / dijkstraSteps / astarSteps / planRouteSteps
  Member 2  race.planner.pickup_steps (Knapsack DP, Greedy), refuel_steps,
            race.events.EventQueue.batches_until  (only if the race package
            is installed on this branch - otherwise listed as unavailable)
  Member 3  trackgen.mst.graph_mst_steps (Kruskal), trackgen.generator.
            generate_steps (MST + backtracking pipeline), championship.sorting
            merge/quick/heap_sort_steps, championship.topk.top_k_steps

Each algorithm entry builds a fresh generator; LabState.step() advances it by
one step and folds the step dict into a small visual state (sets of vertices /
edges, an array snapshot, a log) that the pygame screen draws.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from championship.comparator import Comparator
from championship.scoring import ChampionshipEntry
from championship.sorting import heap_sort_steps, merge_sort_steps, quick_sort_steps
from championship.topk import top_k_steps
from trackgen.generator import CircuitSpec, generate_steps
from trackgen.mst import graph_mst_steps

try:                                   # Member 2's modules (optional on this branch)
    from race.planner import Pickup, pickup_steps, refuel_steps
    from race.events import EventQueue
    from race.resources import TANK as RACE_TANK
    HAVE_RACE = True
except Exception:                      # pragma: no cover - depends on the branch
    HAVE_RACE = False


@dataclass
class LabAlgorithm:
    key: str
    label: str
    owner: str            # "Member 1" | "Member 2" | "Member 3"
    kind: str             # graph | mst | generator | array | knapsack | events
    available: bool = True
    note: str = ""


def demo_entries(n: int = 10) -> List[ChampionshipEntry]:
    """Deterministic standings used when no season has been played yet.
    Racers 3 and 7 are identical in every field except the ID, so the
    racer-ID tie-break is visible in every sort."""
    base = [(0, 61, 2, 14, 71.2), (1, 43, 1, 19, 70.8), (2, 61, 2, 14, 70.9),
            (3, 30, 0, 25, 72.4), (4, 52, 1, 17, 71.9), (5, 12, 0, 33, None),
            (6, 75, 3, 9, 70.1), (7, 30, 0, 25, 72.4), (8, 18, 0, 30, 73.0),
            (9, 52, 2, 18, 71.5)]
    return [ChampionshipEntry(r, p, w, s, b) for r, p, w, s, b in base[:n]]


class LabState:
    def __init__(self, nav, circuit: Optional[dict] = None, entries=None):
        self.nav = nav
        self.graph = nav.graph
        self.circuit = circuit or {}
        self.demo_entries = not entries
        self.entries = list(entries) if entries else demo_entries()
        self.algorithms = self._catalogue()
        self.index = 0
        self.src = self.graph.start_id
        self.dst = self._default_dst()
        self.preset = "Balanced"
        self.playing = False
        self.speed = 8.0               # steps per second while playing
        self._acc = 0.0
        self.reset()

    # ------------------------------------------------------------------
    def _default_dst(self):
        cps = self.graph.checkpoints()
        if cps:
            return cps[min(4, len(cps) - 1)].id
        return self.graph.finish_id

    def _catalogue(self) -> List[LabAlgorithm]:
        m2 = "" if HAVE_RACE else "Member 2's race package is not on this branch yet"
        return [
            LabAlgorithm("bfs", "BFS (min roads)", "Member 1", "graph"),
            LabAlgorithm("dfs", "DFS (cycles)", "Member 1", "graph"),
            LabAlgorithm("dijkstra", "Dijkstra", "Member 1", "graph"),
            LabAlgorithm("astar", "A*", "Member 1", "graph"),
            LabAlgorithm("plan", "Checkpoint lap plan", "Member 1", "graph"),
            LabAlgorithm("knapsack", "Knapsack DP (pickups)", "Member 2", "knapsack", HAVE_RACE, m2),
            LabAlgorithm("greedy", "Greedy (pickups)", "Member 2", "knapsack", HAVE_RACE, m2),
            LabAlgorithm("refuel", "Refuelling DP", "Member 2", "knapsack", HAVE_RACE, m2),
            LabAlgorithm("events", "Event min-heap", "Member 2", "events", HAVE_RACE, m2),
            LabAlgorithm("kruskal", "Kruskal MST (this track)", "Member 3", "mst"),
            LabAlgorithm("generator", "Track generator (MST+backtracking)", "Member 3", "generator"),
            LabAlgorithm("merge", "Merge Sort (standings)", "Member 3", "array"),
            LabAlgorithm("quick", "Quick Sort (standings)", "Member 3", "array"),
            LabAlgorithm("heap", "Heap Sort (standings)", "Member 3", "array"),
            LabAlgorithm("topk", "Top-k heap (k=3)", "Member 3", "array"),
        ]

    @property
    def algo(self) -> LabAlgorithm:
        return self.algorithms[self.index]

    def select(self, index: int) -> None:
        self.index = index % len(self.algorithms)
        self.reset()

    def move(self, delta: int) -> None:
        self.select(self.index + delta)

    def set_endpoints(self, src=None, dst=None) -> None:
        if src is not None:
            self.src = src
        if dst is not None:
            self.dst = dst
        self.reset()

    # ------------------------------------------------------------------
    def reset(self) -> None:
        self.playing = False
        self.steps = 0
        self.done = False
        self.result: Any = None
        self.last: Optional[dict] = None
        self.log: List[str] = []
        self.discovered: set = set()
        self.expanded: set = set()
        self.active_edges: set = set()      # relaxed / tree / accepted
        self.rejected_edges: set = set()
        self.current_edge = None
        self.current_vertex = None
        self.path_edges: List[int] = []
        self.labels: Dict[int, float] = {}
        self.array: List[Any] = [e.racer_id for e in self.entries]
        self.highlight: tuple = ()
        self.gen_points: Dict[int, tuple] = {}
        self.gen_candidates: List[tuple] = []
        self.gen_tree: List[tuple] = []
        self.gen_lap: List[int] = []
        self.gen_marks: Dict[int, str] = {}
        self.gen_extra: List[tuple] = []
        self.cmp = Comparator()
        self.error = ""
        a = self.algo
        if not a.available:
            self.gen = None
            self.error = a.note
            return
        try:
            self.gen = self._make(a.key)
        except Exception as exc:          # show, never crash the Lab
            self.gen = None
            self.error = f"{type(exc).__name__}: {exc}"

    def _make(self, key: str):
        nav, g = self.nav, self.graph
        if key == "bfs":
            return nav.bfsSteps(self.src, self.dst)
        if key == "dfs":
            return nav.dfsSteps(self.src)
        if key == "dijkstra":
            return nav.dijkstraSteps(self.src, self.dst, self.preset)
        if key == "astar":
            return nav.astarSteps(self.src, self.dst, self.preset)
        if key == "plan":
            return nav.planRouteSteps(g.start_id, 1, self.preset)
        if key == "kruskal":
            return graph_mst_steps(g, True)
        if key == "generator":
            seed = (self.circuit.get("generator") or {}).get("seed", 7)
            shape = (self.circuit.get("generator") or {}).get("shape", "oval")
            return generate_steps(CircuitSpec("Lab demo", seed, shape), emit=True,
                                  max_attempts=3)
        if key == "merge":
            return merge_sort_steps(self.entries, self.cmp, True)
        if key == "quick":
            return quick_sort_steps(self.entries, self.cmp, True)
        if key == "heap":
            return heap_sort_steps(self.entries, self.cmp, True)
        if key == "topk":
            return top_k_steps(self.entries, 3, self.cmp, True)
        if key in ("knapsack", "greedy"):
            items = [Pickup(1, 6, 30), Pickup(2, 5, 24), Pickup(3, 5, 24)]   # spec example
            return pickup_steps(items, 10, "dp" if key == "knapsack" else "greedy", True)
        if key == "refuel":
            route = (self.circuit.get("racing") or {}).get("main")
            if not route:
                route = nav.planRouteFrom(g.start_id, 1).edges
            return refuel_steps(g, g.start_id, list(route) * 2, RACE_TANK, False, True)
        if key == "events":
            return self._event_steps()
        raise ValueError(key)

    def _event_steps(self):
        """Run the race engine's EventQueue on a COPY of this track so the
        Lab never changes the live graph."""
        from graph import Navigator
        nav = Navigator(copy.deepcopy(self.graph))
        q = EventQueue(nav)
        evs = self.circuit.get("events") or []
        for ev in evs:
            q.schedule(**ev)
            yield {"op": "schedule", "kind": ev["kind"], "target": ev["target"],
                   "at": ev["at"], "heapOps": q.heap.ops}
        for batch in q.batches_until(10_000):
            yield {"op": "batch", "at": batch[0].at,
                   "events": [f"{e.kind}->{e.target}" for e in batch], "heapOps": q.heap.ops}
        return {"heapOps": q.heap.ops, "pushes": q.heap.pushes, "pops": q.heap.pops}

    # ------------------------------------------------------------------
    def step(self) -> Optional[dict]:
        if self.gen is None or self.done:
            return None
        try:
            s = next(self.gen)
        except StopIteration as stop:
            self.done = True
            self.playing = False
            self.result = stop.value
            self._on_result()
            return None
        except Exception as exc:
            self.done = True
            self.playing = False
            self.error = f"{type(exc).__name__}: {exc}"
            return None
        self.steps += 1
        self.last = s
        self._apply(s)
        return s

    def run_to_end(self, limit: int = 1_000_000) -> None:
        n = 0
        while not self.done and self.gen is not None and n < limit:
            self.step()
            n += 1

    def toggle_play(self) -> None:
        if self.gen is not None and not self.done:
            self.playing = not self.playing

    def update(self, dt: float) -> None:
        if not self.playing:
            return
        self._acc += dt * self.speed
        while self._acc >= 1.0 and self.playing:
            self._acc -= 1.0
            self.step()

    def faster(self):
        self.speed = min(400.0, self.speed * 2)

    def slower(self):
        self.speed = max(1.0, self.speed / 2)

    # ------------------------------------------------------------------
    def _log(self, text: str) -> None:
        self.log.append(text)
        self.log = self.log[-14:]

    def _apply(self, s: dict) -> None:
        op = s.get("op")
        kind = self.algo.kind
        if kind == "graph":
            v = s.get("vertex")
            if op in ("discover", "push"):
                self.discovered.add(v)
                if "cost" in s:
                    self.labels[v] = s["cost"]
            elif op in ("expand", "finish"):
                self.expanded.add(v)
                self.current_vertex = v
            elif op == "examine":
                self.current_edge = s["edge"]
            elif op == "relax":
                self.active_edges.add(s["edge"])
                self.labels[v] = s["cost"]
            elif op == "cycle":
                self.rejected_edges.add(s["edge"])
            if op in ("discover",) and s.get("edge") is not None:
                self.active_edges.add(s["edge"])
            self._log(_fmt(s))
        elif kind == "mst":
            if op == "accept":
                self.active_edges.add(_payload_edge(s, self.graph))
            elif op == "reject":
                self.rejected_edges.add(_payload_edge(s, self.graph))
            if op in ("consider", "accept", "reject"):
                self.current_edge = _payload_edge(s, self.graph)
            self._log(_fmt(s))
        elif kind == "generator":
            if op == "attempt":
                self.gen_points, self.gen_candidates, self.gen_tree = {}, [], []
                self.gen_lap, self.gen_marks, self.gen_extra = [], {}, []
            elif op == "points":
                self.gen_points = s["points"]
            elif op == "candidates":
                self.gen_candidates = s["edges"]
            elif op == "accept":
                self.gen_tree.append((s["u"], s["v"]))
            elif op == "lap":
                self.gen_lap = s["vertices"]
            elif op in ("shortcut", "extra"):
                self.gen_extra.append((s["u"], s["v"], op))
            elif op == "assign" and "vertex" in s:
                self.gen_marks[s["vertex"]] = s["var"]
            elif op == "backtrack":
                for vtx, var in list(self.gen_marks.items()):
                    if var == s["var"]:
                        del self.gen_marks[vtx]
            if op not in ("points", "candidates"):
                self._log(_fmt(s))
            else:
                self._log(f"{op}: {len(s.get('points', s.get('edges', [])))}")
        elif kind == "array":
            if "array" in s:
                self.array = s["array"]
            self.highlight = tuple(s[k] for k in ("i", "j", "lo", "hi", "index", "end")
                                   if k in s and isinstance(s[k], int))
            self._log(_fmt({k: v for k, v in s.items() if k != "array"}))
        else:
            self._log(_fmt(s))

    def _on_result(self) -> None:
        r = self.result
        k = self.algo.kind
        if k == "graph":
            edges = getattr(r, "path_edges", None) or getattr(r, "edges", None) or []
            self.path_edges = list(edges)
            self._log("done: " + self.result_text())
        elif k == "generator":
            self._log("done: " + self.result_text())
        elif k == "array" and r is not None:
            self.array = [getattr(e, "racer_id", e) for e in r]
            self.highlight = ()
            self._log("done: " + self.result_text())
        else:
            self._log("done: " + self.result_text())

    # ------------------------------------------------------------------
    def counters(self) -> Dict[str, Any]:
        """Counters to display: the algorithm's own counters when finished,
        live comparator / heap counts while running."""
        out: Dict[str, Any] = {"steps": self.steps}
        r = self.result
        k = self.algo.kind
        if k == "graph" and r is not None:
            out.update(r.counters.to_dict())
        elif k == "array":
            out.update(self.cmp.stats())
            if r is not None:
                out.update({kk: v for kk, v in getattr(r, "stats", {}).items()
                            if kk in ("heapOps", "timeMs")})
        elif k == "mst" and r is not None:
            out.update({"accepted": len(r.edges), "rejected": len(r.rejected),
                        "finds": r.finds, "unions": r.unions,
                        "weight": round(r.total_weight, 1), "result": r.kind})
        elif k == "generator" and r is not None:
            out.update({"attempts": len(r.attempts), "valid": r.ok})
            if r.ok:
                g = r.data["generator"]
                out.update({"stageA nodes": g["stageA"]["nodes"],
                            "stageA backtracks": g["stageA"]["backtracks"],
                            "stageB nodes": g["stageB"]["nodes"]})
        elif k == "knapsack" and r is not None:
            if hasattr(r, "states"):
                out["states"] = r.states
        elif k == "events" and isinstance(r, dict):
            out.update(r)
        elif k == "events" and self.last:
            out["heapOps"] = self.last.get("heapOps")
        return out

    def result_text(self) -> str:
        r = self.result
        k = self.algo.kind
        if r is None:
            return ""
        if k == "graph":
            if hasattr(r, "found") and hasattr(r, "cost"):
                return (f"found={r.found} cost={r.cost:.4f} dist={r.distance:.0f} "
                        f"roads={len(r.edges)}")
            if hasattr(r, "has_cycle"):
                return f"cycle={r.has_cycle} back edges={len(r.back_edges)} visited={len(r.order)}"
            return f"found={r.found} roads={len(r.path_edges)}"
        if k == "mst":
            return f"{r.kind}, {len(r.edges)} roads, weight {r.total_weight:.0f}"
        if k == "generator":
            if not r.ok:
                return f"no valid circuit in {len(r.attempts)} attempts"
            rej = len(r.rejected)
            return f"valid circuit after {len(r.attempts)} attempt(s), {rej} rejected"
        if k == "array":
            return "order: " + " ".join(str(getattr(e, "racer_id", e)) for e in r)
        if k == "knapsack":
            if hasattr(r, "items"):
                return f"items={list(r.items)} cost={r.cost} benefit={r.benefit}"
            if hasattr(r, "stop_time"):
                return f"stops time={r.stop_time}s final fuel={r.final_fuel / 10:.1f}"
        if k == "events":
            return f"heap ops={r.get('heapOps')}"
        return str(r)[:80]


def _payload_edge(s, graph):
    """Kruskal steps on a circuit carry the circuit edge id as "id"."""
    return s.get("id")


def _fmt(s: dict) -> str:
    parts = []
    for k, v in s.items():
        if k == "op":
            continue
        if isinstance(v, float):
            v = round(v, 3)
        if isinstance(v, (list, tuple, dict)) and len(str(v)) > 30:
            v = "..."
        parts.append(f"{k}={v}")
    return f"{s.get('op', '?')}: " + " ".join(parts)
