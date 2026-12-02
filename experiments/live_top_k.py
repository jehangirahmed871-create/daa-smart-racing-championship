"""Compare the live panel's bounded heap with full championship sorting."""
import argparse
from functools import partial
import json
from pathlib import Path
import random
from time import perf_counter_ns

from championship.comparator import ranking_key
from championship.scoring import ChampionshipEntry, POINTS_TABLE
from championship.topk import top_k
from experiments.common_exp import RESULTS, environment, timing_summary, write_csv
from race import CHAMPIONSHIP_CIRCUITS
from race.grid import GridRace
from race.standings import Championship


def season_entries():
    championship = Championship()
    for number, path in enumerate(CHAMPIONSHIP_CIRCUITS, 1):
        grid = GridRace(json.loads(path.read_text(encoding="utf-8")))
        grid.run()
        championship.record(number, grid)
    return list(championship.entries.values())


def generated_entries(n, seed):
    rng = random.Random(seed)
    profiles = []
    for _ in range(32):
        places = [rng.randint(1, 10) for _ in range(3)]
        profiles.append((sum(POINTS_TABLE[p - 1] for p in places), places.count(1),
                         sum(places), rng.randint(90, 160)))
    entries = [ChampionshipEntry(i, *rng.choice(profiles)) for i in range(n)]
    rng.shuffle(entries)
    return entries


def full_sort(entries, k):
    return sorted(entries, key=ranking_key)[:k]


def measure(dataset, entries, k, runs, seed):
    n = len(entries)
    expected = full_sort(entries, k)
    solvers = [("heap", partial(top_k, entries, k)), ("full_sort", partial(full_sort, entries, k))]
    for _, solve in solvers:
        if solve() != expected:  # discarded warm-up and independent sort check
            raise AssertionError("Top-k differs from the full ranking")
    # Amortize clock overhead on small standings. Each row reports time per query.
    batch = max(1, min(128, 2048 // n))
    group = dict(dataset=dataset, seed=seed, n=n, k=k, queries_per_run=batch)
    raw = []
    for run in range(1, runs + 1):
        for name, solve in solvers:
            start = perf_counter_ns()
            for _ in range(batch):
                result = solve()
            ms = (perf_counter_ns() - start) / (1e6 * batch)
            if result != expected:
                raise AssertionError(f"{name} mismatch in {dataset}, k={k}")
            raw.append({**group, "algorithm": name, "run": run, "time_ms": ms})
        solvers.reverse()
    summary = []
    for name, _ in solvers:
        times = [r["time_ms"] for r in raw if r["algorithm"] == name]
        summary.append({**group, "algorithm": name, "runs": runs, **timing_summary(times)})
    return raw, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[64, 1024, 8192])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--output-dir", type=Path, default=Path(RESULTS))
    args = parser.parse_args()
    if args.runs < 1 or min(args.sizes) < 1:
        parser.error("sizes and runs must be positive")
    print("Environment:", environment())
    real = season_entries()
    print("Three-circuit championship:")
    for place, entry in enumerate(top_k(real, len(real)), 1):
        print(f"  {place}. racer {entry.racer_id}   {entry.total_points} pts   {entry.wins} wins")
    raw, summary = [], []
    datasets = [("championship", real, "")]
    for n in args.sizes:
        datasets.append(("generated", generated_entries(n, args.seed), args.seed))
    for label, entries, seed in datasets:
        n = len(entries)
        for k in sorted({1, min(3, n), max(1, n // 2), max(1, n - 1), n}):
            samples, means = measure(label, entries, k, args.runs, seed)
            raw.extend(samples)
            summary.extend(means)
            print(f"{label:12} n={n:5} k={k:5}  " +
                  "  ".join(f"{r['algorithm']} {r['mean_ms']:.5f} ms" for r in means))
    for filename, rows in (("live_top_k_raw.csv", raw), ("live_top_k_summary.csv", summary)):
        print("Wrote", write_csv(filename, rows, directory=args.output_dir))


if __name__ == "__main__":
    main()
