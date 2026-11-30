import unittest

from graph import Navigator, loadGraph
from race.engine import Race


def circuit():
    types = ["Start", "Checkpoint", "Checkpoint", "Finish"]
    vertices = [dict(id=i, x=i, y=0, type=t,
                     checkpointOrder=i if t == "Checkpoint" else None)
                for i, t in enumerate(types)]
    roads = [(0, 1), (1, 2), (2, 3), (3, 0), (0, 2)]
    edges = [dict(id=i, to=v, distance=1, baseTime=1, fuelCost=1,
                  difficulty=1, directed=True, **{"from": u})
             for i, (u, v) in enumerate(roads)]
    return Navigator(loadGraph(dict(vertices=vertices, edges=edges)))


class RaceTests(unittest.TestCase):
    def test_order_and_early_finish(self):
        race = Race(circuit())
        race.move(4)
        race.move(2)
        self.assertEqual(race.next_checkpoint, 1)
        self.assertEqual(race.lap_times, [])

    def test_two_laps_include_the_return_road(self):
        result = Race(circuit(), time_limit=7).run()
        self.assertEqual(result.status, "finished")
        self.assertEqual(result.lap_times, (3, 4))

    def test_timeout_mid_edge(self):
        result = Race(circuit(), time_limit=1.5).run()
        self.assertEqual((result.status, result.elapsed, result.vertex), ("DNF", 1.5, 1))

    def test_blocked_return(self):
        nav = circuit()
        nav.blockEdge(3)
        result = Race(nav).run()
        self.assertEqual((result.status, result.lap_times), ("DNF", (3,)))

    def test_illegal_departure(self):
        race = Race(circuit())
        with self.assertRaises(ValueError):
            race.move(3)
        race.nav.blockEdge(0)
        with self.assertRaises(ValueError):
            race.move(0)
        self.assertEqual((race.current_vertex, race.elapsed), (0, 0))
