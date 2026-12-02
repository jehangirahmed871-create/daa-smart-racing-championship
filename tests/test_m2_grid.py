import json
from pathlib import Path
import unittest

from race.grid import GridRace
from race.engine import Race
from race.opponents import advise
from race.resources import FUEL_SCALE


DATA = Path(__file__).resolve().parents[1] / "data"
TRACKS = ("harbor_loop", "ridge_pass", "orchard_run")


def circuit(name):
    return json.loads((DATA / (name + ".json")).read_text())


class GridTests(unittest.TestCase):
    def test_complete_tracks_and_reproducible_four_car_races(self):
        for name in TRACKS:
            for method in ("dp", "greedy"):
                with self.subTest(name=name, method=method):
                    runs = []
                    for _ in range(2):
                        steps = []
                        grid = GridRace(circuit(name), planner=method, on_step=steps.append)
                        self.assertGreaterEqual(len(grid.nav.graph.checkpoints()), 10)
                        self.assertGreaterEqual(sum(e.is_shortcut for e in grid.nav.graph.edges.values()), 2)
                        cars = grid.run()
                        self.assertEqual(len(cars), 4)
                        self.assertTrue(all(c.result.status == "finished" and len(c.lap_times) == 2
                                            and c.fuel >= 0 for c in cars))
                        self.assertEqual(cars, sorted(cars, key=lambda c: (c.elapsed, c.id)))
                        runs.append(steps)
                    self.assertEqual(*runs)

    def test_shortcut_fallback_distance_reroute_and_fixed_detour(self):
        data = circuit("harbor_loop")
        shortcut = data["racing"]["shortcuts"][0]
        detour = data["racing"]["detours"][0]
        for closed in (False, True):
            if closed:
                data["events"].append(dict(at=0, kind="shortcut", target=shortcut, value=False))
            steps = []
            GridRace(data, laps=1, on_step=steps.append).run()
            used = {i: [s["edge"] for s in steps if s["op"] == "depart" and s["racer"] == i]
                    for i in range(4)}
            self.assertTrue(set(detour["path"]).issubset(used[1]))
            self.assertNotIn(shortcut, used[1])
            for i in (2, 3):
                self.assertEqual(shortcut in used[i], not closed)

    def test_shared_pickup_and_number_of_global_events(self):
        data = circuit("harbor_loop")
        data["vertices"][1]["type"] = "NitroPickup"
        data["events"] = [dict(at=0, kind="road_blockage", target=0, duration=3)]
        steps = []
        GridRace(data, laps=1, budget=0, on_step=steps.append).run()
        self.assertEqual(len([s for s in steps if s["op"] == "events"]), 2)
        self.assertEqual([s["racer"] for s in steps if s["op"] == "pickup" and s["vertex"] == 1], [0])

    def test_timeout_charges_distance_and_keeps_last_vertex(self):
        cars = GridRace(circuit("harbor_loop"), time_limit=2, budget=0).run()
        for car in cars:
            self.assertEqual((car.result.reason, car.current_vertex, car.elapsed), ("time limit", 0, 2))
            self.assertLess(car.fuel, 100)

    def test_opponents_buy_at_the_first_on_route_station_below_threshold(self):
        grid = GridRace(circuit("harbor_loop"))
        for car in grid.cars[1:]:
            car.current_vertex = 4
            car.checkpoint_index = 2
            car.fuel_ticks = 250
            self.assertEqual(car.decide(grid.nav).purchase, 0)
            car.fuel_ticks = 249
            self.assertEqual(car.decide(grid.nav).purchase, 400)

    def test_minimum_distance_can_choose_a_slower_road(self):
        grid = GridRace(circuit("harbor_loop"))
        fixed, shortcut, distance = grid.cars[1:]
        for car in (fixed, shortcut, distance):
            car.current_vertex = 6
            car.checkpoint_index = 4
        self.assertEqual(fixed.decide(grid.nav).edge, shortcut.decide(grid.nav).edge)
        self.assertNotEqual(fixed.decide(grid.nav).edge, distance.decide(grid.nav).edge)

    def test_advice_replays_as_legal_player_actions(self):
        for method in ("dp", "greedy"):
            grid = GridRace(circuit("harbor_loop"), laps=1)
            trace = []
            car = Race(grid.nav, laps=1, on_step=trace.append)
            car.fuel_ticks = 600
            route = grid.nav.planRoute(car).edges
            advice = advise(car, grid.nav, grid.lines, route, 10, method)
            self.assertTrue(advice.pickups)
            self.assertLessEqual(advice.cost, 10)
            for eid, amount in zip(advice.edges, advice.fuel_plan.purchases):
                if amount:
                    car.refuel(amount / FUEL_SCALE)
                car.move(eid)
            collected = {s["vertex"] for s in trace if s["op"] == "pickup"}
            self.assertTrue(set(advice.pickups) <= collected)
            self.assertEqual(car.fuel_ticks, advice.fuel_plan.final_fuel)
            self.assertEqual(car.result.status, "finished")
