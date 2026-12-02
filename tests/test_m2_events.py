import json
from pathlib import Path
import unittest

from graph import Navigator, loadGraph
from race.engine import Race
from race.events import EventQueue
from tests.m2_helpers import pit_race, track


DEMO = Path(__file__).resolve().parents[1] / "data" / "demo_race.json"


class EventQueueTests(unittest.TestCase):
    def setUp(self):
        self.nav = Navigator(loadGraph(DEMO))
        self.queue = EventQueue(self.nav)

    def advance(self, at):
        return list(self.queue.batches_until(at))

    def test_same_time_priority_sequence_and_default_expiries(self):
        for kind, target in (("nitro_booster", 3), ("fuel_station", 1),
                             ("speed_restriction", 3), ("oil_spill", 1),
                             ("shortcut", 2), ("road_blockage", 0), ("oil_spill", 0)):
            self.queue.schedule(2, kind, target)
        batch, = self.advance(2)
        self.assertEqual([e.priority for e in batch], [1, 2, 3, 3, 4, 5, 6])
        self.assertEqual([e.id for e in batch if e.kind == "oil_spill"], [4, 7])
        expiries = [e for batch in self.advance(32) for e in batch]
        self.assertEqual([(e.at, e.expires) for e in expiries],
                         [(17, 3), (22, 4), (22, 7), (27, 1), (32, 2)])
        self.assertTrue(self.nav.graph.edge(0).is_blocked)

    def test_lazy_cancellation_does_not_create_an_expiry(self):
        first = self.queue.schedule(1, "oil_spill", 0)
        self.queue.schedule(2, "road_blockage", 1)
        self.assertTrue(self.queue.cancel(first))
        self.assertFalse(self.queue.cancel(first))
        self.assertEqual((len(self.queue.heap), self.queue.heap.pops), (2, 0))
        self.assertEqual(self.queue.next_time, 2)
        self.assertEqual(self.queue.heap.pops, 1)
        self.advance(30)
        self.assertEqual((self.queue.heap.pushes, self.queue.heap.pops), (2, 2))
        self.assertEqual(self.nav.graph.edge(0).extra_difficulty, 0)

    def test_invalid_targets_values_and_times_leave_queue_untouched(self):
        for at, kind, target, value, duration in (
            (-1, "road_blockage", 0, True, None),
            (1, "unknown", 0, True, None),
            (1, "oil_spill", 88, 2, 10),
            (1, "shortcut", 0, True, None),
            (1, "fuel_station", 3, False, 3),
            (1, "nitro_booster", 1, True, 3),
            (1, "nitro_booster", 3, False, 3),
            (1, "oil_spill", 0, 5, 3),
            (1, "road_blockage", 0, 1, None),
            (1, "speed_restriction", 0, float("nan"), 5),
            (1, "speed_restriction", 0, 2, 0),
        ):
            with self.subTest(kind=kind, target=target), self.assertRaises(ValueError):
                self.queue.schedule(at, kind, target, value=value, duration=duration)
        self.assertEqual(self.queue.heap.pushes, 0)
        self.advance(3)
        with self.assertRaises(ValueError):
            self.queue.schedule(2, "oil_spill", 1)

    def test_overlap_restores_original_road_modifiers(self):
        self.nav.setEdgeEffects(1, time_factor=1.25, extra_difficulty=1, obstacle_penalty=0.1)
        edge = self.nav.graph.edge(1)
        self.queue.schedule(0, "oil_spill", 1, value=2, duration=5)
        self.queue.schedule(0, "speed_restriction", 1, value=3, duration=8)
        self.queue.schedule(1, "oil_spill", 1, value=4, duration=10)
        self.queue.schedule(1, "speed_restriction", 1, value=2, duration=12)
        self.advance(5)
        self.assertEqual((edge.extra_difficulty, edge.effective_difficulty, edge.time_factor), (4, 5, 3))
        self.advance(8)
        self.assertEqual((edge.extra_difficulty, edge.time_factor), (4, 2))
        self.advance(11)
        self.assertEqual((edge.extra_difficulty, edge.obstacle_penalty), (1, 0.1))
        self.advance(13)
        self.assertEqual((edge.time_factor, edge.status), (1.25, "Restricted"))

    def test_independent_blockages_override_open_shortcut(self):
        edge = self.nav.graph.edge(2)
        self.queue.schedule(0, "road_blockage", 2, duration=3)
        self.queue.schedule(0, "shortcut", 2, value=True, duration=8)
        self.queue.schedule(1, "road_blockage", 2, duration=4)
        self.advance(3)
        self.assertTrue(edge.is_blocked)
        self.advance(5)
        self.assertFalse(edge.is_blocked)
        self.advance(8)
        self.assertTrue(edge.is_blocked)

    def test_last_active_station_command_wins_in_trigger_order(self):
        station = self.nav.graph.vertex(1)
        self.queue.schedule(2, "fuel_station", 1, value=True, duration=5)
        self.queue.schedule(0, "fuel_station", 1, value=False, duration=10)
        for time, expected in ((0, False), (2, True), (7, False), (10, True)):
            self.advance(time)
            self.assertEqual(station.active, expected)

    def test_collected_booster_and_its_old_expiries(self):
        pickup = self.nav.graph.vertex(3)
        for start in (0, 1, 4):
            self.queue.schedule(start, "nitro_booster", 3, duration=5)
        self.advance(1)
        self.assertTrue(self.queue.collect_pickup(3))
        self.assertFalse(self.queue.collect_pickup(3))
        self.advance(6)
        self.assertTrue(pickup.active)
        self.advance(9)
        self.assertFalse(pickup.active)

    def test_fractional_expiry_joins_the_same_timestamp_batch(self):
        self.queue.schedule(0.1, "oil_spill", 1, duration=0.2)
        self.queue.schedule(0.3, "road_blockage", 0)
        _, batch = self.advance(0.3)
        self.assertEqual([e.kind for e in batch], ["road_blockage", "oil_spill"])


class EventRaceTests(unittest.TestCase):
    def test_finish_entered_edge_and_route_once_after_simultaneous_changes(self):
        nav = track(["Start", "Intersection", "Intersection", "Finish"],
                    [(0, 1, 2, 10, 1), (1, 3, 1, 10, 1),
                     (1, 2, 1, 5, 1), (2, 3, 1, 5, 1)])
        nav.blockEdge(2)
        steps = []
        race = Race(nav, laps=1, on_step=steps.append)
        race.events.schedule(1, "oil_spill", 0)
        race.events.schedule(1, "road_blockage", 0)
        race.events.schedule(2, "road_blockage", 1)
        race.events.schedule(2, "road_blockage", 2, value=False)
        self.assertEqual(race.run().status, "finished")
        self.assertEqual([(s["time"], s["edges"]) for s in steps if s["op"] in ("route", "reroute")],
                         [(0, (0, 1)), (2, (2, 3))])
        self.assertEqual(sum(s["op"] == "reroute" for s in steps), 1)
        self.assertEqual((race.elapsed, race.fuel), (4, 80))

    def test_checkpoint_prefix_then_wait_for_reopening(self):
        nav = track(["Start", "Checkpoint", "Finish"], [(0, 1, 3, 1, 1), (1, 2, 2, 1, 1)])
        steps = []
        race = Race(nav, laps=1, on_step=steps.append)
        race.events.schedule(0, "road_blockage", 1, duration=7)
        self.assertEqual(race.run().lap_times, (9,))
        wait, = [s for s in steps if s["op"] == "wait"]
        self.assertEqual((wait["time"], wait["vertex"], wait["until"]), (3, 1, 7))

    def test_only_relevant_pending_changes_justify_waiting(self):
        race = pit_race()
        race.move(0)
        race.nav.setVertexActive(1, False)
        race.events.schedule(5, "fuel_station", 1, value=True)
        self.assertEqual(race.run().elapsed, 13)
        self.assertEqual(race.result.status, "finished")

        race = pit_race()
        race.events.schedule(0, "road_blockage", 0)
        race.events.schedule(5, "fuel_station", 1, value=True)
        reopen = race.events.schedule(10, "road_blockage", 0, value=False)
        race.events.cancel(reopen)
        self.assertEqual((race.run().reason, race.elapsed), ("no reachable route", 0))

    def test_deadline_during_wait_does_not_fire_later_reopening(self):
        race = pit_race(time_limit=6)
        race.events.schedule(0, "road_blockage", 0, duration=7)
        self.assertEqual((race.run().reason, race.elapsed), ("time limit", 6))
        self.assertTrue(race.graph.edge(0).is_blocked)
        self.assertEqual(race.events.next_time, 7)

    def test_exact_arrival_expiry_precedes_collection(self):
        race = Race(track(["Start", "NitroPickup", "Finish"],
                          [(0, 1, 2, 1, 1), (1, 2, 2, 1, 1)]), laps=1)
        race.nav.setVertexActive(1, False)
        race.events.schedule(0, "nitro_booster", 1, duration=2)
        race.move(0)
        self.assertEqual(race.nitro_charges, 1)

    def test_demo_replays_identically_and_uses_all_six_event_kinds(self):
        data = json.loads(DEMO.read_text())
        def replay():
            steps = []
            race = Race(Navigator(loadGraph(data)), on_step=steps.append)
            for event in data["events"]:
                race.events.schedule(**event)
            race.activate_nitro()
            return race.run(), steps

        result, steps = replay()
        self.assertEqual((result, steps), replay())
        self.assertEqual(result.status, "finished")
        self.assertEqual(len(result.lap_times), 2)
        self.assertTrue({"boost", "wait", "refuel", "pickup"} <= {s["op"] for s in steps})
        kinds = {e.kind for s in steps if s["op"] == "events" for e in s["batch"]}
        self.assertEqual(len(kinds), 6)
