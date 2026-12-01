"""Advanced Challenge 2 - multi-objective route planning.

Part A  Preset comparison: for each circuit (demo_presets.json, sample_circuit.json)
        route Start -> Finish under Balanced / Speed / Economy / Safety and re-cost
        every chosen route under every preset (the trade-off matrix).  Also plans
        the full checkpoint-ordered lap under each preset.
Part B  Weight sweep: interpolate the weight vector linearly from preset P to
        preset Q, w(a) = (1-a)*w_P + a*w_Q for a = 0, 0.05, ..., 1, and record the
        route Dijkstra picks.  The points where the route changes show how the
        chosen route depends on the weights (a scalarised objective only ever
        returns routes on the convex hull of the Pareto front).
Part C  Pareto check: enumerate simple Start -> Finish routes on the demo circuit
        (bounded DFS, same limits as the Route Planner) and mark which are
        Pareto-optimal on (distance, time, fuel, difficulty, obstacle) and which of
        those no weight setting of the sweep ever selected.
Run     python -m experiments.challenge2_presets
Output  experiments/results/ch2_presets.csv, ch2_cross_costs.csv, ch2_sweep.csv,
        ch2_pareto.csv, ch2_sweep.png (if matplotlib is installed)
"""
import itertools
import os

from experiments.common_exp import environment, try_pyplot, write_csv
from experiments.graphgen import ROOT
from graph import CostModel, loadGraph
from graph.cost import PRESETS, Weights
from graph.routing import dijkstra, plan_route, route_metrics
from graph.traversal import alternative_routes

CIRCUITS = ("demo_presets.json", "sample_circuit.json", "circuit_1_lakeside_oval.json",
            "circuit_2_twin_peaks.json", "circuit_3_hairpin_drop.json")
STEPS = 20


def mix(p, q, a):
    wp, wq = PRESETS[p], PRESETS[q]
    return Weights(*[(1 - a) * getattr(wp, k) + a * getattr(wq, k) for k in "dtfro"])


def criteria(g, edges):
    """Un-weighted totals: what the player actually trades off."""
    m = route_metrics(g, CostModel(g, "Balanced"), edges)
    diff = sum(g.edges[e].effective_difficulty * g.edges[e].distance for e in edges)
    obst = sum(g.edges[e].obstacle_penalty for e in edges)
    return {"distance": round(m["distance"], 2), "time": round(m["time"], 2),
            "fuel": round(m["fuel"], 2),
            "difficulty_x_dist": round(diff, 2), "obstacle": round(obst, 3)}


def main():
    print("environment:", environment())
    presets_rows, cross_rows, sweep_rows, pareto_rows = [], [], [], []
    for fname in CIRCUITS:
        g = loadGraph(os.path.join(ROOT, "data", fname))
        s, t = g.start_id, g.finish_id
        chosen = {}
        # ---- Part A: one route per preset + full lap -------------------
        for p in PRESETS:
            model = CostModel(g, p)
            r = dijkstra(g, s, t, model)
            chosen[p] = r
            lap = plan_route(g, s, 1, model) if g.checkpoints() else None
            row = {"circuit": fname, "preset": p, "route_vertices": "-".join(map(str, r.vertices)),
                   "route_edges": "-".join(map(str, r.edges)), "cost": round(r.cost, 5)}
            row.update(criteria(g, r.edges))
            if lap is not None:
                row.update({"lap_found": lap.found, "lap_cost": round(lap.cost, 5),
                            "lap_distance": round(lap.distance, 2), "lap_time": round(lap.time, 2),
                            "lap_fuel": round(lap.fuel, 2), "lap_edges": len(lap.edges),
                            "lap_route": "-".join(map(str, lap.edges))})
            presets_rows.append(row)
        distinct = len({tuple(r.edges) for r in chosen.values()})
        laps = {r["lap_route"] for r in presets_rows if r["circuit"] == fname and "lap_route" in r}
        print(f"{fname}: {distinct} distinct Start->Finish routes, {len(laps)} distinct full-lap plans across the 4 presets")
        for p, r in chosen.items():
            cross = {"circuit": fname, "route_of": p}
            for q in PRESETS:
                cross[f"cost_under_{q}"] = round(CostModel(g, q).path_cost(r.edges), 5)
            cross_rows.append(cross)
        # ---- Part B: weight sweeps between every pair of presets -------
        for p, q in itertools.combinations(PRESETS, 2):
            prev = None
            for i in range(STEPS + 1):
                a = i / STEPS
                model = CostModel(g, mix(p, q, a))
                r = dijkstra(g, s, t, model)
                key = "-".join(map(str, r.edges))
                sweep_rows.append({"circuit": fname, "from": p, "to": q, "alpha": a,
                                   "route_edges": key, "cost": round(r.cost, 5),
                                   "changed": prev is not None and key != prev,
                                   **criteria(g, r.edges)})
                prev = key
        # ---- Part C: Pareto front of enumerated routes ------------------
        alts = alternative_routes(g, s, t, main_edges=(), max_routes=50)
        swept = {row["route_edges"] for row in sweep_rows if row["circuit"] == fname}
        swept |= {"-".join(map(str, r.edges)) for r in chosen.values()}
        # candidate set = bounded enumeration + every route some weighting chose, so the
        # Pareto test is never fooled by the enumeration limit missing the optimum
        routes, seen = [], set()
        for edges in [list(x.edges) for x in alts.routes] + [list(map(int, k.split("-"))) for k in sorted(swept) if k]:
            key = "-".join(map(str, edges))
            if key not in seen:
                seen.add(key); routes.append(edges)
        truncated = alts.truncated
        crit = [criteria(g, e) for e in routes]
        keys = ("distance", "time", "fuel", "difficulty_x_dist", "obstacle")
        for i, (edges, c) in enumerate(zip(routes, crit)):
            dominated = any(all(o[k] <= c[k] for k in keys) and any(o[k] < c[k] for k in keys)
                            for j, o in enumerate(crit) if j != i)
            pareto_rows.append({"circuit": fname, "route_edges": "-".join(map(str, edges)),
                                "pareto_optimal": not dominated,
                                "chosen_by_some_weighting": "-".join(map(str, edges)) in swept, **c})
        n_par = sum(1 for r in pareto_rows if r["circuit"] == fname and r["pareto_optimal"])
        n_miss = sum(1 for r in pareto_rows if r["circuit"] == fname and r["pareto_optimal"]
                     and not r["chosen_by_some_weighting"])
        print(f"  {len(routes)} candidate routes (enumeration truncated: {truncated}), {n_par} Pareto-optimal, "
              f"{n_miss} Pareto-optimal routes never chosen by any swept weighting")
    for name, rows in (("ch2_presets.csv", presets_rows), ("ch2_cross_costs.csv", cross_rows),
                       ("ch2_sweep.csv", sweep_rows), ("ch2_pareto.csv", pareto_rows)):
        fields = sorted({k for r in rows for k in r}, key=lambda k: list(rows[0]).index(k)
                        if k in rows[0] else 99)
        print("wrote", write_csv(name, rows, fields))
    plt = try_pyplot()
    if plt:
        demo = [r for r in sweep_rows if r["circuit"] == "demo_presets.json"]
        pairs = list(itertools.combinations(PRESETS, 2))
        fig, axes = plt.subplots(2, 3, figsize=(10, 5.5), sharey=True)
        for ax, (p, q) in zip(axes.flat, pairs):
            pts = [r for r in demo if r["from"] == p and r["to"] == q]
            labels = sorted({r["route_edges"] for r in pts})
            ax.step([r["alpha"] for r in pts], [r["distance"] for r in pts], where="post")
            ax.set_title(f"{p} -> {q} ({len(labels)} routes)", fontsize=9)
            ax.set_xlabel("alpha"); ax.grid(alpha=.3)
        axes[0][0].set_ylabel("chosen route distance"); axes[1][0].set_ylabel("chosen route distance")
        fig.suptitle("Challenge 2: chosen route as weights move between presets (demo circuit)")
        fig.tight_layout()
        fig.savefig(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "ch2_sweep.png"), dpi=150)


if __name__ == "__main__":
    main()
