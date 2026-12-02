"""Experiment 3. Compare the race pickup planners and enumerate small instances."""
import argparse
from functools import partial
from itertools import combinations
from pathlib import Path
import random
from time import perf_counter_ns

from experiments.common_exp import RESULTS, environment, timing_summary, try_pyplot, write_csv
from race.planner import Pickup, Selection, select_pickups


EXAMPLES = (
    # (name, detour budget, (cost, benefit) for A/B/C, greedy and optimal benefits)
    ("statement", 10, ((6, 30), (5, 24), (5, 24)), 30, 48),
    ("team-budget-8", 8, ((3, 7), (4, 8), (4, 8)), 15, 16),
    ("team-budget-6", 6, ((2, 7), (3, 9), (3, 9)), 16, 18),
)
EXHAUSTIVE_LIMIT = 12


def instances(sizes, budgets, seed):
    for name, budget, pairs, greedy, optimal in EXAMPLES:
        items = [Pickup(i, cost, value) for i, (cost, value) in enumerate(pairs, 1)]
        yield name, items, budget, (greedy, optimal)
    rng = random.Random(seed)
    pool = [Pickup(i, rng.randint(0, 12), rng.randint(0, 40)) for i in range(1, max(sizes) + 1)]
    for n in sizes:
        for budget in budgets:
            yield "generated", pool[:n], budget, None


def exhaustive(items, budget):
    """Independent oracle. Check every subset, retaining one benefit-maximizing witness."""
    best, cost, benefit = (), 0, 0
    for count in range(1, len(items) + 1):
        for subset in combinations(items, count):
            spent = sum(item.cost for item in subset)
            if spent <= budget:
                gained = sum(item.benefit for item in subset)
                if gained > benefit:
                    best, cost, benefit = subset, spent, gained
    return Selection(tuple(item.id for item in best), cost, benefit, 2 ** len(items))


def verify(items, budget, plans, expected):
    by_id = {i.id: i for i in items}
    for method, plan in plans.items():
        ids = set(plan.items)
        if len(ids) != len(plan.items) or not ids <= by_id.keys():
            raise AssertionError(f"{method} returned duplicate or unknown pickups")
        cost = sum(by_id[i].cost for i in ids)
        benefit = sum(by_id[i].benefit for i in ids)
        if (cost, benefit) != (plan.cost, plan.benefit) or cost > budget:
            raise AssertionError(f"{method} returned an infeasible or inconsistent selection")
    greedy, dp = plans["greedy"].benefit, plans["dp"].benefit
    if greedy > dp or (expected is not None and (greedy, dp) != expected):
        raise AssertionError(f"Unexpected greedy/DP benefits {(greedy, dp)} at budget {budget}")
    if "exhaustive" in plans and plans["exhaustive"].benefit != dp:
        raise AssertionError(f"DP benefit differs from exhaustive search at budget {budget}")


def measure(name, items, budget, expected, seed, runs):
    solvers = {"dp": partial(select_pickups, items, budget),
               "greedy": partial(select_pickups, items, budget, "greedy")}
    if len(items) <= EXHAUSTIVE_LIMIT:
        solvers["exhaustive"] = partial(exhaustive, items, budget)
    plans = {method: solve() for method, solve in solvers.items()}  # untimed warm-up
    verify(items, budget, plans, expected)

    def result_fields(method, plan):
        return {
            "case": name, "seed": seed if name == "generated" else "", "items": len(items),
            "budget": budget, "algorithm": method, "selected_ids": " ".join(map(str, plan.items)),
            "cost": plan.cost, "benefit": plan.benefit,
            "dp_states": plan.states if method == "dp" else "",
            "items_considered": plan.states if method == "greedy" else "",
            "subsets_examined": plan.states if method == "exhaustive" else "",
        }

    raw, summary = [], []
    times = {method: [] for method in solvers}
    order = list(solvers)
    for run in range(1, runs + 1):
        for method in order:
            solve = solvers[method]
            start = perf_counter_ns()
            result = solve()
            ms = (perf_counter_ns() - start) / 1e6
            times[method].append(ms)
            if result != plans[method]:
                raise AssertionError(f"{method} changed selection between repeated runs")
            raw.append({**result_fields(method, result), "run": run, "time_ms": ms})
        order = order[1:] + order[:1]
    for method in solvers:
        summary.append({**result_fields(method, plans[method]), "runs": runs, **timing_summary(times[method])})
    return raw, summary


def chart(summary, directory):
    plt = try_pyplot()
    if plt is None:
        print("Install matplotlib to regenerate the chart.")
        return
    fig, (quality, scaling) = plt.subplots(1, 2, figsize=(10, 4.4), layout="constrained")
    labels = ["Statement", "Team (B=8)", "Team (B=6)"]
    for method, offset in (("greedy", -0.18), ("dp", 0.18)):
        values = [r["benefit"] for r in summary if r["case"] != "generated" and r["algorithm"] == method]
        bars = quality.bar([i + offset for i in range(len(values))], values, 0.36, label=method.upper())
        quality.bar_label(bars)
    quality.set(xticks=range(3), xticklabels=labels, ylabel="Selected benefit", title="Pickup counterexamples")
    quality.margins(y=0.17)
    quality.legend()
    points = [r for r in summary if r["case"] == "generated" and r["algorithm"] == "dp"]
    for budget in sorted({r["budget"] for r in points}):
        series = sorted((r["items"], r["mean_ms"]) for r in points if r["budget"] == budget)
        scaling.plot(*zip(*series), marker="o", label=f"B={budget}")
    scaling.set(xlabel="Number of pickups", ylabel="Mean DP time (ms)", title="Cost of a larger detour budget")
    scaling.grid(alpha=0.25)
    scaling.legend()
    fig.savefig(directory / "exp3_pickups.png", dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[6, 12, 24, 48, 96])
    parser.add_argument("--budgets", nargs="+", type=int, default=[0, 10, 40, 100])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--output-dir", type=Path, default=Path(RESULTS))
    args = parser.parse_args()
    if min(args.sizes) < 0 or min(args.budgets) < 0 or args.runs < 1:
        parser.error("sizes and budgets must be nonnegative and runs must be positive")
    print("Environment:", environment())
    raw, summary = [], []
    for name, items, budget, expected in instances(args.sizes, args.budgets, args.seed):
        rows, means = measure(name, items, budget, expected, args.seed, args.runs)
        raw.extend(rows)
        summary.extend(means)
        scores = ", ".join(f"{r['algorithm']}={r['benefit']}" for r in means)
        print(f"{name:14}  items={len(items):3}  budget={budget:3}  benefit: {scores}")
    for filename, rows in (("exp3_raw.csv", raw), ("exp3_summary.csv", summary)):
        print("Wrote", write_csv(filename, rows, directory=args.output_dir))
    chart(summary, args.output_dir)


if __name__ == "__main__":
    main()
