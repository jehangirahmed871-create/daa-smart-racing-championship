"""Act 4 - constraint-based placement by BACKTRACKING (Section 5.4).

A small, generic depth-first backtracking solver.  The track generator uses it
twice (stage A: checkpoints, Start/Finish and fuel stations on the lap;
stage B: nitro pickups, detour, dead end and obstacles off the lap).

    solve(variables, domain, check, goal)
      variables   ordered list of names to assign
      domain(var, assignment)        -> candidate values, in the order tried
      check(var, value, assignment)  -> None if consistent, else the NAME of the
                                        pruning rule that rejects it
      goal(assignment)               -> None if a full assignment is acceptable,
                                        else the name of the failed rule

Pruning happens at every node: an inconsistent value is discarded before its
subtree is explored, which is what makes the search practical.  Worst case is
still exponential: with d values per variable and n variables up to
O(d^n) nodes.  A hard node limit stops the search (reported, never a freeze);
the generator then retries with a new seed, up to a documented retry limit.

Counters: nodes (values tried), prunes per rule, backtracks, depth reached.
Steps (Algorithm Lab): try | prune | assign | backtrack | solution | limit
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

from common.steps import run_to_completion


@dataclass
class BacktrackResult:
    solution: Optional[Dict[str, Any]]
    nodes: int
    backtracks: int
    prunes: Dict[str, int]
    max_depth: int
    hit_limit: bool

    @property
    def found(self) -> bool:
        return self.solution is not None

    def summary(self) -> str:
        p = ", ".join(f"{k}={v}" for k, v in sorted(self.prunes.items())) or "none"
        status = "solved" if self.found else ("node limit" if self.hit_limit else "no solution")
        return (f"{status}: {self.nodes} nodes, {self.backtracks} backtracks, "
                f"depth {self.max_depth}, prunes [{p}]")


def solve_steps(variables: Sequence[str],
                domain: Callable[[str, dict], Sequence[Any]],
                check: Callable[[str, Any, dict], Optional[str]],
                goal: Optional[Callable[[dict], Optional[str]]] = None,
                node_limit: int = 200_000, emit: bool = True):
    variables = list(variables)
    assignment: Dict[str, Any] = {}
    prunes: Counter = Counter()
    nodes = backtracks = max_depth = 0
    hit_limit = False
    # explicit stack of iterators (no recursion-limit issues)
    stack: List[Any] = []
    if not variables:
        reason = goal(assignment) if goal else None
        return BacktrackResult(None if reason else {}, 0, 0, {}, 0, False)
    stack.append(iter(domain(variables[0], assignment)))
    while stack:
        depth = len(stack) - 1
        var = variables[depth]
        advanced = False
        for value in stack[-1]:
            nodes += 1
            if nodes > node_limit:
                hit_limit = True
                break
            if emit:
                yield {"op": "try", "var": var, "value": value, "depth": depth}
            rule = check(var, value, assignment)
            if rule is not None:
                prunes[rule] += 1
                if emit:
                    yield {"op": "prune", "var": var, "value": value, "rule": rule}
                continue
            assignment[var] = value
            max_depth = max(max_depth, depth + 1)
            if emit:
                yield {"op": "assign", "var": var, "value": value, "depth": depth}
            if depth + 1 == len(variables):
                rule = goal(assignment) if goal else None
                if rule is None:
                    if emit:
                        yield {"op": "solution", "assignment": dict(assignment)}
                    return BacktrackResult(dict(assignment), nodes, backtracks,
                                           dict(prunes), max_depth, False)
                prunes[rule] += 1
                if emit:
                    yield {"op": "prune", "var": var, "value": value, "rule": rule}
                del assignment[var]
                continue
            stack.append(iter(domain(variables[depth + 1], assignment)))
            advanced = True
            break
        if hit_limit:
            if emit:
                yield {"op": "limit", "nodes": nodes}
            break
        if not advanced:
            stack.pop()
            backtracks += 1
            if stack:
                prev = variables[len(stack) - 1]
                assignment.pop(prev, None)
                if emit:
                    yield {"op": "backtrack", "var": prev}
    return BacktrackResult(None, nodes, backtracks, dict(prunes), max_depth, hit_limit)


def solve(variables, domain, check, goal=None, node_limit=200_000) -> BacktrackResult:
    return run_to_completion(solve_steps(variables, domain, check, goal, node_limit, emit=False))
