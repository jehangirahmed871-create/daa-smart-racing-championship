"""Advanced Challenge 1 - automatic track generation, with rejected candidates.

    python -m experiments.challenge1_trackgen

1. Regenerates the three championship circuits and records, per circuit, the
   attempts, Kruskal backbone weight, lap length, backtracking nodes /
   backtracks / prunes per rule, and the validator report.
2. Shows INVALID candidates being rejected and why:
     a) generator, k = 1 nearest neighbour  -> candidate graph disconnected,
        Kruskal would give a spanning forest  (stage: connectivity)
     b) generator, only 14 ring points      -> lap loop too short (stage: lap)
     c) validator, checkpoint 5 cut off      -> ordered-checkpoints, all-reachable
     d) validator, a main road made one-way backwards -> racing-lines
     e) validator, every fuel station removed -> minimum-content, fuel-plan
     f) validator, data/sample_circuit.json  -> fuel-plan (needs > 100 fuel
        between refuelling points)
3. Draws the three circuits (ch1_circuits.png) and the rejected disconnected
   candidate (ch1_rejected_forest.png).

Outputs in experiments/results/: ch1_circuits.csv, ch1_validation.csv,
ch1_rejections.csv, ch1_circuits.png, ch1_rejected_forest.png
"""
from __future__ import annotations

import copy
import json
import os
import random

from experiments.common_exp import RESULTS, try_pyplot, write_csv
from trackgen.circuits import CIRCUIT_FILES, SPECS
from trackgen.generator import CircuitSpec, candidate_roads, generate, place_points
from trackgen.mst import kruskal
from trackgen.validator import validate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def circuits_table():
    rows, checks = [], []
    for (fname, spec), path in zip(SPECS, CIRCUIT_FILES):
        res = generate(spec)
        g = res.data["generator"]
        rep = validate(path)
        rows.append({
            "circuit": spec.name, "file": fname, "shape": spec.shape, "seed": spec.seed,
            "attempts": len(res.attempts), "rejectedAttempts": len(res.rejected),
            "vertices": g["vertices"], "roads": g["roads"], "candidateRoads": g["candidates"],
            "mstWeight": g["mstWeight"], "lapVertices": g["lapVertices"],
            "fuelStations": g["stations"], "extraRoads": g["extraRoads"],
            "stageA_nodes": g["stageA"]["nodes"], "stageA_backtracks": g["stageA"]["backtracks"],
            "stageA_prunes": json.dumps(g["stageA"]["prunes"], sort_keys=True),
            "stageB_nodes": g["stageB"]["nodes"], "stageB_backtracks": g["stageB"]["backtracks"],
            "stageB_prunes": json.dumps(g["stageB"]["prunes"], sort_keys=True),
            "valid": rep.ok})
        for c in rep.checks:
            checks.append({"circuit": spec.name, "check": c.name, "passed": c.passed,
                           "detail": c.detail})
        print(f"{spec.name}: {rep.summary()}")
    return rows, checks


def rejections():
    out = []

    def gen_case(label, spec):
        r = generate(spec, max_attempts=3)
        for a in r.attempts:
            out.append({"candidate": label, "source": "generator", "attempt": a.attempt,
                        "rejectedAt": a.stage, "reason": a.reason})
        print(f"{label}: {r.attempts[0].stage} -> {r.attempts[0].reason}")

    gen_case("k=1 nearest-neighbour candidates", CircuitSpec("bad-k1", 4, "oval", k_neighbors=1))
    gen_case("only 14 ring points", CircuitSpec("bad-short", 4, "oval", n_ring=14, n_satellites=6))

    def val_case(label, data):
        rep = validate(data)
        for c in rep.failed:
            out.append({"candidate": label, "source": "validator", "attempt": "",
                        "rejectedAt": c.name, "reason": c.detail})
        print(f"{label}: {rep.summary()}")
        assert not rep.ok

    d = load(CIRCUIT_FILES[0])
    cp5 = next(v["id"] for v in d["vertices"] if v["checkpointOrder"] == 5)
    d["edges"] = [e for e in d["edges"] if cp5 not in (e["from"], e["to"])]
    d.pop("racing"), d.pop("events")
    val_case("Lakeside Oval with checkpoint 5 cut off", d)

    d = load(CIRCUIT_FILES[1])
    d.pop("events")
    e = d["edges"][d["racing"]["main"][3]]
    e["directed"] = True
    e["from"], e["to"] = e["to"], e["from"]
    val_case("Twin Peaks with main road 3 one-way backwards", d)

    d = load(CIRCUIT_FILES[2])
    d.pop("events")
    for v in d["vertices"]:
        if v["type"] == "FuelStation":
            v["type"] = "Intersection"
    val_case("Hairpin Drop without fuel stations", d)

    val_case("data/sample_circuit.json", load(os.path.join(ROOT, "data", "sample_circuit.json")))
    return out


def draw_circuits():
    plt = try_pyplot()
    if plt is None:
        return
    col = {"Start": "#2ca02c", "Finish": "black", "Checkpoint": "#1f77b4",
           "FuelStation": "#ff9f1c", "NitroPickup": "#17becf", "DeadEnd": "#d62728",
           "Intersection": "#999999"}
    fig, axes = plt.subplots(1, 3, figsize=(19, 6))
    for ax, path in zip(axes, CIRCUIT_FILES):
        d = load(path)
        V = {v["id"]: v for v in d["vertices"]}
        for e in d["edges"]:
            a, b = V[e["from"]], V[e["to"]]
            c = "#7b52d6" if e["isShortcut"] else ("#d62728" if e.get("obstaclePenalty") else "#555")
            ax.plot([a["x"], b["x"]], [a["y"], b["y"]], color=c,
                    ls="--" if e["directed"] else "-", lw=2 if e["isShortcut"] else 1.2)
        for v in d["vertices"]:
            ax.scatter(v["x"], v["y"], c=col[v["type"]], s=70, zorder=3,
                       marker="s" if v["type"] == "FuelStation" else
                       ("D" if v["type"] == "NitroPickup" else "o"))
            if v["checkpointOrder"]:
                ax.annotate(str(v["checkpointOrder"]), (v["x"], v["y"]), fontsize=9,
                            xytext=(5, 5), textcoords="offset points")
        ax.set_title(f"{d['name']}  ({len(d['vertices'])} vertices, {len(d['edges'])} roads)")
        ax.set_aspect("equal")
        ax.invert_yaxis()
        ax.axis("off")
    fig.text(0.5, 0.02, "blue = checkpoints (order), green = Start, black = Finish, orange square = "
             "fuel, cyan diamond = nitro, red dot = dead end, purple dashed = one-way shortcut, "
             "red road = obstacle, dashed = one-way", ha="center", fontsize=10)
    fig.savefig(os.path.join(RESULTS, "ch1_circuits.png"), dpi=100, bbox_inches="tight")
    plt.close(fig)

    # rejected candidate: k = 1 -> spanning forest
    spec = CircuitSpec("bad-k1", 4, "oval", k_neighbors=1)
    pts = place_points(spec, random.Random(spec.seed * 1000))
    cands = candidate_roads(pts, 1)
    forest = kruskal(list(pts), cands)
    fig, ax = plt.subplots(figsize=(8, 5.5))
    for u, v, *_ in forest.edges:
        ax.plot([pts[u][0], pts[v][0]], [pts[u][1], pts[v][1]], "#1f77b4", lw=2)
    ax.scatter([p[0] for p in pts.values()], [p[1] for p in pts.values()], c="#555", s=25, zorder=3)
    ax.set_title(f"Rejected candidate (k = 1): Kruskal -> {forest.kind}")
    ax.set_aspect("equal")
    ax.invert_yaxis()
    ax.axis("off")
    fig.savefig(os.path.join(RESULTS, "ch1_rejected_forest.png"), dpi=100, bbox_inches="tight")
    plt.close(fig)


def main():
    rows, checks = circuits_table()
    rej = rejections()
    write_csv("ch1_circuits.csv", rows)
    write_csv("ch1_validation.csv", checks)
    write_csv("ch1_rejections.csv", rej)
    draw_circuits()
    print("wrote experiments/results/ch1_*.csv and charts")


if __name__ == "__main__":
    main()
