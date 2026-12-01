"""Member 3: Kruskal MST, backtracking, validator, generator and the 3 circuit files."""
import copy
import json
import os
import unittest

from graph import Navigator, loadGraph
from trackgen.backtracking import solve
from trackgen.circuits import CIRCUIT_FILES, SPECS
from trackgen.generator import CircuitSpec, candidate_roads, generate, place_points
from trackgen.geometry import bridges, crosses
from trackgen.mst import UnionFind, graph_mst_steps, kruskal
from trackgen.validator import simulate_fuel, validate
from common.steps import run_to_completion

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class TestKruskal(unittest.TestCase):
    def test_classic_example(self):
        V = "ABCDE"
        E = [("A", "B", 1), ("B", "C", 4), ("A", "C", 3), ("C", "D", 2), ("D", "E", 5),
             ("B", "E", 7), ("C", "E", 6)]
        r = kruskal(V, E)
        self.assertTrue(r.is_tree)
        self.assertEqual(len(r.edges), 4)
        self.assertEqual(r.total_weight, 11)

    def test_matches_brute_force_on_small_graph(self):
        import itertools
        V = list(range(5))
        E = [(0, 1, 2), (0, 2, 2), (1, 2, 1), (1, 3, 5), (2, 3, 3), (3, 4, 1), (2, 4, 4), (0, 4, 9)]
        best = None
        for combo in itertools.combinations(E, 4):
            uf = UnionFind(V)
            if all(uf.union(u, v) for u, v, _ in combo):
                w = sum(c[2] for c in combo)
                best = w if best is None else min(best, w)
        self.assertEqual(kruskal(V, E).total_weight, best)

    def test_disconnected_gives_spanning_forest_not_tree(self):
        r = kruskal([1, 2, 3, 4, 5], [(1, 2, 1), (2, 3, 1), (4, 5, 1)])
        self.assertFalse(r.is_tree)
        self.assertEqual(r.components, 2)
        self.assertEqual(len(r.edges), 3)              # V - c
        self.assertIn("forest", r.kind)

    def test_single_vertex_and_bad_input(self):
        r = kruskal([1], [])
        self.assertTrue(r.is_tree)
        self.assertEqual(r.edges, [])
        with self.assertRaises(ValueError):
            kruskal([1, 2], [(1, 3, 1)])
        with self.assertRaises(ValueError):
            kruskal([1, 2], [(1, 2, -1)])

    def test_on_circuit_is_spanning_tree(self):
        g = loadGraph(CIRCUIT_FILES[0])
        r = run_to_completion(graph_mst_steps(g, False))
        self.assertTrue(r.is_tree)
        self.assertEqual(len(r.edges), len(g.vertices) - 1)


class TestBacktracking(unittest.TestCase):
    def test_n_queens_and_pruning_counts(self):
        n = 6
        res = solve([f"r{i}" for i in range(n)], lambda v, a: range(n),
                    lambda v, c, a: "attack" if any(
                        c == c2 or abs(c - c2) == abs(int(v[1:]) - int(k[1:]))
                        for k, c2 in a.items()) else None)
        self.assertTrue(res.found)
        self.assertGreater(res.prunes["attack"], 0)
        self.assertGreater(res.backtracks, 0)

    def test_no_solution_and_node_limit(self):
        res = solve(["a", "b"], lambda v, a: [1, 2], lambda v, x, a: "same" if x in a.values() else None,
                    goal=lambda a: "never")
        self.assertFalse(res.found)
        self.assertFalse(res.hit_limit)
        res = solve(["a", "b", "c"], lambda v, a: range(100), lambda v, x, a: None,
                    goal=lambda a: "never", node_limit=50)
        self.assertTrue(res.hit_limit)


class TestGeometry(unittest.TestCase):
    def test_crossing(self):
        self.assertTrue(crosses((0, 0), (2, 2), (0, 2), (2, 0)))
        self.assertFalse(crosses((0, 0), (2, 2), (2, 2), (3, 0)))       # shared endpoint
        self.assertFalse(crosses((0, 0), (1, 0), (0, 1), (1, 1)))

    def test_bridges(self):
        # triangle 1-2-3 plus pendant 3-4 and a parallel pair 4-5 / 4-5
        E = [(0, 1, 2), (1, 2, 3), (2, 3, 1), (3, 3, 4), (4, 4, 5), (5, 4, 5)]
        self.assertEqual(bridges([1, 2, 3, 4, 5], E), {3})


class TestValidator(unittest.TestCase):
    def test_three_circuit_files_exist_and_are_valid(self):
        self.assertEqual(len(CIRCUIT_FILES), 3)
        for path in CIRCUIT_FILES:
            with self.subTest(path=os.path.basename(path)):
                rep = validate(path)
                self.assertTrue(rep.ok, rep.summary())
                g = loadGraph(path)
                self.assertGreaterEqual(len(g.checkpoints()), 10)
                self.assertGreaterEqual(sum(e.is_shortcut for e in g.edges.values()), 2)
                nav = Navigator(g)
                self.assertTrue(nav.hasCycle())
                self.assertTrue(nav.deadEnds())
                self.assertTrue(g.vertices_of_type("FuelStation"))
                self.assertTrue(g.vertices_of_type("NitroPickup"))
                self.assertTrue(any(e.directed for e in g.edges.values()))

    def test_circuits_have_different_topologies(self):
        sigs = set()
        for path in CIRCUIT_FILES:
            g = loadGraph(path)
            sigs.add((len(g.vertices), len(g.edges),
                      tuple(sorted(len(list(g.neighbors(v))) for v in g.vertices))))
        self.assertEqual(len(sigs), 3)

    def test_rejects_unreachable_checkpoint(self):
        data = load(CIRCUIT_FILES[0])
        cp5 = next(v["id"] for v in data["vertices"] if v["checkpointOrder"] == 5)
        data["edges"] = [e for e in data["edges"] if cp5 not in (e["from"], e["to"])]
        data.pop("racing")
        data.pop("events")
        rep = validate(data)
        self.assertFalse(rep.ok)
        failed = {c.name for c in rep.failed}
        self.assertIn("ordered-checkpoints", failed)
        self.assertIn("all-reachable", failed)

    def test_rejects_wrong_one_way_direction(self):
        data = load(CIRCUIT_FILES[1])
        data.pop("events")
        main = data["racing"]["main"]
        e = data["edges"][main[3]]
        e["directed"] = True
        e["from"], e["to"] = e["to"], e["from"]        # main road now points backwards
        rep = validate(data)
        self.assertFalse(rep.ok)
        self.assertIn("racing-lines", {c.name for c in rep.failed})

    def test_rejects_when_no_fuel_stations(self):
        data = load(CIRCUIT_FILES[2])
        for v in data["vertices"]:
            if v["type"] == "FuelStation":
                v["type"] = "Intersection"
        data.pop("events")
        rep = validate(data, laps=3)
        failed = {c.name for c in rep.failed}
        self.assertIn("minimum-content", failed)
        self.assertIn("fuel-plan", failed)

    def test_rejects_sample_circuit_fuel(self):
        rep = validate(os.path.join(ROOT, "data", "sample_circuit.json"))
        self.assertEqual([c.name for c in rep.failed], ["fuel-plan"])

    def test_rejects_bad_format(self):
        rep = validate({"vertices": [{"id": 0, "x": 0, "y": 0, "type": "Start"}], "edges": []})
        self.assertFalse(rep.ok)
        rep = validate({"vertices": [], "edges": [{"id": 0}]})
        self.assertEqual(rep.checks[0].name, "format")
        self.assertFalse(rep.ok)

    def test_simulate_fuel(self):
        g = loadGraph(CIRCUIT_FILES[0])
        data = load(CIRCUIT_FILES[0])
        ok, low, dry, stops = simulate_fuel(g, g.start_id, data["racing"]["main"] * 2)
        self.assertTrue(ok)
        self.assertGreater(stops, 0)
        ok, *_ = simulate_fuel(g, g.start_id, data["racing"]["main"] * 2, tank=20, max_purchase=0)
        self.assertFalse(ok)


class TestGenerator(unittest.TestCase):
    def test_deterministic(self):
        spec = CircuitSpec("T", 5, "oval")
        a, b = generate(spec), generate(spec)
        self.assertTrue(a.ok)
        self.assertEqual(json.dumps(a.data, sort_keys=True), json.dumps(b.data, sort_keys=True))

    def test_each_shape_generates_a_valid_track(self):
        for shape in ("oval", "peanut", "teardrop"):
            with self.subTest(shape=shape):
                r = generate(CircuitSpec("T", 9, shape))
                self.assertTrue(r.ok, [a.reason for a in r.attempts])
                self.assertTrue(r.report.ok)

    def test_disconnected_candidates_are_rejected(self):
        r = generate(CircuitSpec("T", 4, "oval", k_neighbors=1), max_attempts=3)
        self.assertFalse(r.ok)
        self.assertTrue(all(a.stage == "connectivity" for a in r.attempts))
        self.assertIn("spanning forest", r.attempts[0].reason)

    def test_candidate_roads_are_planar(self):
        import random
        pts = place_points(CircuitSpec("T", 1), random.Random(1))
        roads = candidate_roads(pts, 4)
        for (a, b, _), (c, d, _) in ((x, y) for i, x in enumerate(roads) for y in roads[i + 1:]):
            self.assertFalse(crosses(pts[a], pts[b], pts[c], pts[d]))

    def test_files_match_generator(self):
        for (fname, spec), path in zip(SPECS, CIRCUIT_FILES):
            with self.subTest(circuit=fname):
                r = generate(spec)
                self.assertEqual(json.dumps(r.data, sort_keys=True),
                                 json.dumps(load(path), sort_keys=True))

    def test_distance_never_below_straight_line(self):
        import math
        for path in CIRCUIT_FILES:
            g = loadGraph(path)
            for e in g.edges.values():
                a, b = g.vertices[e.frm], g.vertices[e.to]
                self.assertGreaterEqual(e.distance + 1e-6, math.hypot(a.x - b.x, a.y - b.y) - 0.15)


if __name__ == "__main__":
    unittest.main()
