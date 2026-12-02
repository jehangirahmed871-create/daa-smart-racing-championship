import itertools
import random
import unittest

from race.planner import Pickup, refuel_plan, select_pickups
from race.resources import MAX_PURCHASE, TANK, fuel_ticks
from tests.m2_helpers import track


class PlannerTests(unittest.TestCase):
    def test_three_greedy_counterexamples(self):
        for costs, values, budget, greedy, optimal in [
            ([6, 5, 5], [30, 24, 24], 10, 30, 48),
            ([3, 4, 4], [7, 8, 8], 8, 15, 16),
            ([2, 3, 3], [7, 9, 9], 6, 16, 18),
        ]:
            items = [Pickup(i, c, v) for i, (c, v) in enumerate(zip(costs, values))]
            self.assertEqual(select_pickups(items, budget, "greedy").benefit, greedy)
            self.assertEqual(select_pickups(items, budget).benefit, optimal)

    def test_small_cases_against_all_subsets(self):
        rng = random.Random(123)
        for _ in range(80):
            items = [Pickup(i, rng.randrange(5), rng.randrange(8)) for i in range(6)]
            budget = rng.randrange(9)
            slots = rng.randrange(7)
            feasible = [s for k in range(slots+1) for s in itertools.combinations(items, k)
                        if sum(i.cost for i in s) <= budget]
            plan = select_pickups(items, budget, slots=slots)
            self.assertEqual(plan.benefit, max(sum(i.benefit for i in s) for s in feasible))
            self.assertIn(tuple(items[i] for i in plan.items), feasible)

    def test_free_items_and_ratio_ties(self):
        items = [Pickup(3, 1, 1), Pickup(2, 0, 0), Pickup(1, 1, 1), Pickup(4, 0, 8)]
        self.assertEqual(select_pickups(items, 1, "greedy").items, (4, 1))
        self.assertEqual(select_pickups(items, 0).items, (4,))

    def test_refuelling_against_every_purchase(self):
        nav = track(["Start", "FuelStation", "FuelStation", "Finish"],
                    [(0, 1, 1, 1, 1), (1, 2, 1, 24, 1), (2, 3, 1, 25, 1)])
        # Start the query at the first station with actual fuel already depleted.
        for start in (0, 100, 245, 490, TANK):
            plan = refuel_plan(nav.graph, 1, [1, 2], start)
            stops = []
            for a in range(min(MAX_PURCHASE, TANK-start)+1):
                f = start + a - 240
                if f >= 0:
                    for b in range(min(MAX_PURCHASE, TANK-f)+1):
                        if f+b >= 250:
                            stops.append(int(a > 0) + int(b > 0))
            self.assertEqual(plan.stop_time, 5*min(stops))
            fuel = start
            for eid, buy in zip([1, 2], plan.purchases):
                self.assertLessEqual(buy, min(MAX_PURCHASE, TANK-fuel))
                fuel += buy - fuel_ticks(nav.graph.edge(eid).effective_fuel)
                self.assertGreaterEqual(fuel, 0)
            self.assertEqual(fuel, plan.final_fuel)
        nav.setVertexActive(1, False)
        self.assertIsNone(refuel_plan(nav.graph, 1, [1, 2], 0))
