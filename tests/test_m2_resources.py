import unittest

from race.engine import Race
from race.resources import fuel_ticks
from tests.m2_helpers import pit_race, track


class ResourceTests(unittest.TestCase):
    def test_difficulty_and_fuel_rounding(self):
        race = Race(track(["Start", "Finish"], [(0, 1, 1, 2.1, 2)]), laps=1)
        self.assertEqual(race.fuel, 100)
        race.move(0)
        self.assertEqual(race.fuel, 97.6)  # 2.31 units -> 24 tenths
        self.assertEqual(fuel_ticks(0.1 + 0.2), 3)

    def test_station_limit_granularity_and_one_purchase_per_visit(self):
        race = pit_race()
        with self.assertRaises(ValueError):
            race.refuel()
        race.move(0)
        self.assertEqual(race.refuel(0), 0)
        for invalid in (40.1, -1, 0.01, float("nan")):
            with self.assertRaises(ValueError):
                race.refuel(invalid)
        self.assertEqual(race.refuel(35.5), 35.5)
        self.assertEqual((race.fuel, race.elapsed), (75.5, 7))
        with self.assertRaises(ValueError):
            race.refuel(1)
        self.assertEqual(race.refuel(), 0)
        race.move(1)
        self.assertEqual((race.fuel, race.result.status), (5.5, "finished"))

    def test_full_tank_and_unavailable_station(self):
        race = Race(track(["Start", "FuelStation", "Finish"],
                          [(0, 1, 1, 0, 1), (1, 2, 1, 0, 1)]))
        race.move(0)
        self.assertEqual(race.refuel(), 0)
        with self.assertRaises(ValueError):
            race.refuel(0.1)
        race.nav.setVertexActive(1, False)
        with self.assertRaises(ValueError):
            race.refuel()
        self.assertEqual((race.fuel, race.elapsed), (100, 1))

    def test_accepted_stop_finishes_during_outage(self):
        race = pit_race()
        race.events.schedule(3, "fuel_station", 1)
        race.move(0)
        self.assertEqual(race.refuel(), 40)
        self.assertEqual((race.graph.vertex(1).active, race.fuel, race.elapsed), (False, 80, 7))

    def test_interrupted_refuel_never_credits_purchase(self):
        race = pit_race(time_limit=4)
        race.move(0)
        self.assertEqual(race.refuel(), 0)
        self.assertEqual((race.fuel, race.elapsed, race.result.reason), (40, 4, "time limit"))

    def test_insufficient_fuel_rejects_departure_and_offers_recovery(self):
        race = pit_race()
        race.move(0)
        with self.assertRaisesRegex(ValueError, "Insufficient fuel"):
            race.move(1)
        self.assertEqual((race.current_vertex, race.fuel, race.elapsed), (1, 40, 2))
        self.assertEqual(race.run().status, "finished")
        self.assertEqual(race.fuel, 10)

    def test_partial_boost_then_expiry_mid_edge(self):
        race = Race(track(["Start", "Intersection", "Finish"],
                          [(0, 1, 3, 3, 1), (1, 2, 6, 6, 1)]), laps=1)
        race.activate_nitro()
        race.move(0)
        self.assertEqual((race.boost_remaining, race.fuel), (2, 94))
        with self.assertRaises(ValueError):
            race.activate_nitro()
        race.move(1)
        self.assertEqual((race.elapsed, race.fuel, race.boost_remaining), (7, 85, 0))

    def test_boost_respects_speed_cap(self):
        race = Race(track(["Start", "Finish"], [(0, 1, 10, 10, 1)]), laps=1)
        race.events.schedule(0, "speed_restriction", 0, value=2)
        race.activate_nitro()
        race.move(0)
        self.assertEqual((race.elapsed, race.fuel), (20, 88))

    def test_fractional_boosted_arrival_with_exactly_one_tank(self):
        # First road takes 4/3 s. The next road must get exactly the remaining
        # boost time allowed by the clock used to check the route's affordability.
        race = Race(track(["Start", "Intersection", "Finish"],
                          [(0, 1, 2, 20, 1), (1, 2, 8, 40, 1)]), laps=1)
        race.activate_nitro()
        self.assertEqual(race.run().status, "finished")
        self.assertAlmostEqual(race.elapsed, 8)
        self.assertEqual(race.fuel, 0)

    def test_mid_edge_timeout_charges_only_distance_driven(self):
        race = Race(track(["Start", "Finish"], [(0, 1, 10, 10, 1)]), time_limit=5)
        race.activate_nitro()
        race.move(0)
        self.assertEqual((race.elapsed, race.current_vertex, race.fuel), (5, 0, 87))
        self.assertEqual(race.result.reason, "time limit")

    def test_zero_time_road_charges_normal_fuel(self):
        race = Race(track(["Start", "Finish"], [(0, 1, 0, 3, 1)]), laps=1)
        race.activate_nitro()
        race.move(0)
        self.assertEqual((race.elapsed, race.fuel, race.boost_remaining), (0, 97, 4))

    def test_pickup_capacity_and_availability(self):
        race = Race(track(["Start"] + ["NitroPickup"] * 4 + ["Finish"],
                          [(i, i + 1, 1, 0, 1) for i in range(5)]))
        race.nav.setVertexActive(1, False)
        race.move(0)
        self.assertEqual(race.nitro_charges, 1)
        for edge in (1, 2, 3):
            race.move(edge)
        self.assertEqual(race.nitro_charges, 3)
        self.assertFalse(race.graph.vertex(2).active)
        self.assertTrue(race.graph.vertex(4).active)  # left for another racer

    def test_feasible_fuel_detour_with_station(self):
        steps = []
        race = Race(track(["Start", "FuelStation", "Finish"],
                          [(0, 2, 1, 101, 1), (0, 1, 2, 60, 1), (1, 2, 3, 75, 1)]),
                    laps=1, on_step=steps.append)
        self.assertEqual(race.run().status, "finished")
        self.assertEqual(steps[0]["reason"], "fuel detour")
        self.assertEqual((race.fuel, race.elapsed), (5, 10))

    def test_infeasible_recovery_terminates_with_reachable_station_cycle(self):
        race = Race(track(["Start", "FuelStation", "Finish"],
                          [(0, 1, 0, 0, 1), (1, 0, 0, 0, 1), (1, 2, 1, 101, 1)]))
        self.assertEqual((race.run().reason, race.elapsed), ("insufficient fuel", 0))

    def test_wait_out_unaffordable_boost(self):
        race = Race(track(["Start", "Finish"], [(0, 1, 3, 75, 1)]), laps=1)
        race.activate_nitro()
        self.assertEqual(race.run().status, "finished")
        self.assertEqual((race.fuel, race.elapsed), (25, 7))
