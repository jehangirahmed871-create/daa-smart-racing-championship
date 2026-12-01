"""Experiment 5 - Merge / Quick / Heap Sort and size-k heap top-k (Section 7).

    python -m experiments.exp5_sorting_topk [--quick]

Inputs: ChampionshipEntry records generated with a seeded RNG, in four orders
  random      shuffled
  sorted      already in ranking order (e.g. last race's standings)
  reverse     reverse ranking order
  duplicates  only 2 values per field -> large groups equal on points, wins,
              position sum and best lap, separated only by racer ID
Sizes n = 100 .. 10 000.  Every algorithm sorts the SAME instance with the SAME
counted comparator.  Correctness is checked once per instance, outside the
timed runs (all methods must equal sorted(key=ranking_key)).  Timing: 1 warm-up
+ REPEATS timed runs, GC collected before each; time includes the copy of the
input list each sort makes (data-structure initialisation), excludes input
generation.  Quick Sort is also run with the 'median3' and 'first' pivot rules
to show their measured behaviour.

Top-k: n = 5000 random entries, k from 1 to n; size-k heap vs heapify+k pops vs
full Merge Sort.

Outputs (experiments/results/): exp5_raw.csv (every timed run), exp5_summary.csv,
exp5_topk_raw.csv, exp5_topk_summary.csv, exp5_sorting.png, exp5_topk.png.
"""
from __future__ import annotations

import math
import random
import sys
from time import perf_counter

from championship.comparator import Comparator, ranking_key
from championship.scoring import ChampionshipEntry
from championship.sorting import heap_sort, merge_sort, quick_sort
from championship.topk import top_k, top_k_heapify
from experiments.common_exp import environment, quiet_gc, stats, try_pyplot, write_csv

SIZES = [100, 500, 1000, 2000, 5000, 10000]
ORDERS = ["random", "sorted", "reverse", "duplicates"]
REPEATS = 5
TOPK_N = 5000
TOPK_K = [1, 5, 10, 50, 100, 500, 1000, 2500, 4000, 5000]

METHODS = {
    "merge": lambda xs, c: merge_sort(xs, c),
    "quick": lambda xs, c: quick_sort(xs, c),                       # middle pivot (default)
    "heap": lambda xs, c: heap_sort(xs, c),
    "quick-median3": lambda xs, c: quick_sort(xs, c, pivot="median3"),
    "quick-first": lambda xs, c: quick_sort(xs, c, pivot="first"),
}


def make_entries(n: int, order: str, seed: int):
    rng = random.Random(seed)
    xs = []
    for r in range(n):
        if order == "duplicates":
            xs.append(ChampionshipEntry(r, rng.choice((40, 60)), rng.choice((0, 2)),
                                        rng.choice((9, 14)), rng.choice((None, 70.5))))
        else:
            xs.append(ChampionshipEntry(r, rng.randint(0, 25 * 10), rng.randint(0, 10),
                                        rng.randint(10, 100),
                                        rng.choice((None, round(rng.uniform(60, 90), 3)))))
    rng.shuffle(xs)
    if order == "sorted":
        xs.sort(key=ranking_key)
    elif order == "reverse":
        xs.sort(key=ranking_key, reverse=True)
    return xs


def time_run(fn, xs):
    c = Comparator()
    quiet_gc()
    t0 = perf_counter()
    fn(xs, c)
    return (perf_counter() - t0) * 1000.0, c.comparisons


def run_sorting(sizes, repeats):
    raw, summary = [], []
    for n in sizes:
        for order in ORDERS:
            xs = make_entries(n, order, seed=1000 + n)
            expected = [e.racer_id for e in sorted(xs, key=ranking_key)]
            for name, fn in METHODS.items():
                if name == "quick-first" and order in ("sorted", "reverse") and n > 2000:
                    continue            # O(n^2): ~5e7 comparisons, minutes per run
                got = [e.racer_id for e in fn(xs, Comparator())]
                assert got == expected, f"{name} wrong on {order} n={n}"
                fn(xs, Comparator())                       # warm-up
                times, comps = [], None
                for rep in range(repeats):
                    ms, comps = time_run(fn, xs)
                    times.append(ms)
                    raw.append({"n": n, "order": order, "method": name, "run": rep,
                                "timeMs": round(ms, 4), "comparisons": comps})
                st = stats(times)
                summary.append({"n": n, "order": order, "method": name,
                                "meanMs": round(st["mean"], 4), "medianMs": round(st["median"], 4),
                                "stdMs": round(st["std"], 4), "comparisons": comps,
                                "comparisonsPerNlog2N": round(comps / (n * math.log2(n)), 3),
                                "correct": True})
                print(f"n={n:>6} {order:<10} {name:<14} {st['mean']:9.2f} ms  {comps:>9} cmp")
    return raw, summary


def run_topk(n, ks, repeats):
    xs = make_entries(n, "random", seed=77)
    full_order = [e.racer_id for e in merge_sort(xs)]
    raw, summary = [], []
    methods = {"size-k heap": lambda c, k: top_k(xs, k, c),
               "heapify+k pops": lambda c, k: top_k_heapify(xs, k, c),
               "full merge sort": lambda c, k: merge_sort(xs, c)[:k]}
    for k in ks:
        for name, fn in methods.items():
            got = [e.racer_id for e in fn(Comparator(), k)]
            assert got == full_order[:k], f"{name} k={k} mismatch"
            fn(Comparator(), k)
            times, comps = [], None
            for rep in range(repeats):
                c = Comparator()
                quiet_gc()
                t0 = perf_counter()
                fn(c, k)
                ms = (perf_counter() - t0) * 1000.0
                comps = c.comparisons
                times.append(ms)
                raw.append({"n": n, "k": k, "method": name, "run": rep,
                            "timeMs": round(ms, 4), "comparisons": comps})
            st = stats(times)
            summary.append({"n": n, "k": k, "method": name, "meanMs": round(st["mean"], 4),
                            "medianMs": round(st["median"], 4), "stdMs": round(st["std"], 4),
                            "comparisons": comps, "matchesFullSort": True})
            print(f"top-k n={n} k={k:>5} {name:<16} {st['mean']:9.2f} ms  {comps:>8} cmp")
    return raw, summary


def charts(summary, tk_summary):
    plt = try_pyplot()
    if plt is None:
        return
    fig, axes = plt.subplots(1, 4, figsize=(20, 4.6), sharey=True)
    for ax, order in zip(axes, ORDERS):
        for name in ("merge", "quick", "heap", "quick-median3"):
            rows = [r for r in summary if r["order"] == order and r["method"] == name]
            ax.plot([r["n"] for r in rows], [r["comparisons"] for r in rows], marker="o",
                    label=name)
        ns = sorted({r["n"] for r in summary})
        ax.plot(ns, [n * math.log2(n) for n in ns], "k--", lw=1, label="n log2 n")
        ax.set_title(f"{order} input")
        ax.set_xlabel("n")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("comparisons")
    axes[0].legend(fontsize=8)
    fig.suptitle("Experiment 5: comparisons by sort method (common comparator)")
    fig.tight_layout()
    fig.savefig(_out("exp5_sorting.png"), dpi=110)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
    for name in ("size-k heap", "heapify+k pops", "full merge sort"):
        rows = [r for r in tk_summary if r["method"] == name]
        axes[0].plot([r["k"] for r in rows], [r["comparisons"] for r in rows], marker="o", label=name)
        axes[1].plot([r["k"] for r in rows], [r["meanMs"] for r in rows], marker="o", label=name)
    for ax, lab in zip(axes, ("comparisons", "mean time (ms)")):
        ax.set_xscale("log")
        ax.set_xlabel("k  (n = %d)" % TOPK_N)
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3)
    axes[0].legend()
    fig.suptitle("Experiment 5: top-k retrieval vs full sort")
    fig.tight_layout()
    fig.savefig(_out("exp5_topk.png"), dpi=110)
    plt.close(fig)


def _out(name):
    import os
    from experiments.common_exp import RESULTS
    os.makedirs(RESULTS, exist_ok=True)
    return os.path.join(RESULTS, name)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    sizes, repeats, ks = SIZES, REPEATS, TOPK_K
    if "--quick" in argv:
        sizes, repeats, ks = [100, 500, 1000], 2, [1, 10, 100, 1000]
    print("environment:", environment())
    raw, summary = run_sorting(sizes, repeats)
    tk_raw, tk_summary = run_topk(TOPK_N if "--quick" not in argv else 1000, ks, repeats)
    write_csv("exp5_raw.csv", raw)
    write_csv("exp5_summary.csv", summary)
    write_csv("exp5_topk_raw.csv", tk_raw)
    write_csv("exp5_topk_summary.csv", tk_summary)
    write_csv("exp5_environment.csv", [environment()])
    charts(summary, tk_summary)
    print("wrote experiments/results/exp5_*.csv and charts")


if __name__ == "__main__":
    main()
