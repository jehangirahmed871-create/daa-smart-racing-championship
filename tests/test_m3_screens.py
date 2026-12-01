"""Member 3: Algorithm Lab, Dashboard and Main Menu logic (headless)."""
import json
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from graph import Navigator, loadGraph
from gui.dashboard_state import DashboardState, demo_synthetic_season
from gui.lab_state import LabState
from trackgen.circuits import CIRCUIT_FILES


def circuit(i=0):
    with open(CIRCUIT_FILES[i], "r", encoding="utf-8") as f:
        return json.load(f)


class TestLab(unittest.TestCase):
    def setUp(self):
        d = circuit()
        self.nav = Navigator(loadGraph(d))
        self.lab = LabState(self.nav, d)

    def test_every_available_algorithm_runs_to_the_end(self):
        for i, a in enumerate(self.lab.algorithms):
            if not a.available:
                continue
            with self.subTest(algorithm=a.key):
                self.lab.select(i)
                self.lab.run_to_end()
                self.assertTrue(self.lab.done, self.lab.error)
                self.assertEqual(self.lab.error, "")
                self.assertGreater(self.lab.steps, 0)
                self.assertTrue(self.lab.result_text())

    def test_lab_uses_the_gameplay_result(self):
        """Lab Dijkstra == the Navigator's shortestPath used by the race."""
        lab = self.lab
        lab.select([a.key for a in lab.algorithms].index("dijkstra"))
        lab.run_to_end()
        ref = self.nav.shortestPath(lab.src, lab.dst, lab.preset)
        self.assertEqual(lab.result.edges, ref.edges)
        self.assertAlmostEqual(lab.result.cost, ref.cost)

    def test_sort_steps_finish_in_ranking_order(self):
        lab = self.lab
        for key in ("merge", "quick", "heap"):
            lab.select([a.key for a in lab.algorithms].index(key))
            lab.run_to_end()
            self.assertEqual(lab.array, [6, 2, 0, 9, 4, 1, 3, 7, 8, 5])

    def test_step_and_play_controls(self):
        lab = self.lab
        lab.select(0)
        lab.step()
        self.assertEqual(lab.steps, 1)
        lab.toggle_play()
        lab.update(1.0)
        self.assertGreater(lab.steps, 1)
        lab.reset()
        self.assertEqual(lab.steps, 0)
        self.assertFalse(lab.playing)

    def test_does_not_change_the_live_graph(self):
        before = self.nav.graph.version
        for i in range(len(self.lab.algorithms)):
            self.lab.select(i)
            self.lab.run_to_end()
        self.assertEqual(self.nav.graph.version, before)


class TestDashboard(unittest.TestCase):
    def test_synthetic_season(self):
        d = DashboardState(demo_synthetic_season())
        self.assertTrue(d.agree)
        self.assertTrue(d.topk_matches)
        self.assertEqual(len(d.standings_rows()), 10)
        self.assertEqual(d.tie_break_pairs(), [(3, 8)])
        for m in ("quick", "heap", "merge"):
            d.cycle_method()
            self.assertTrue(d.agree)
        d.change_k(+100)
        self.assertEqual(d.k, 10)
        d.change_k(-100)
        self.assertEqual(d.k, 1)

    def test_empty_season(self):
        d = DashboardState()
        self.assertTrue(d.agree)
        self.assertEqual(d.last_race_rows(), [])


class TestMenu(unittest.TestCase):
    def test_menu_opens_every_screen_and_returns(self):
        import pygame
        pygame.init()
        from gui.menu import MainMenu, HAVE_RACING
        m = MainMenu()
        surf = pygame.display.set_mode(m.size)
        esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="")
        for opener in (m.open_planner, m.open_lab, m.open_dashboard):
            opener()
            self.assertEqual(m.mode, "screen")
            m.update(0.1)
            m.draw(surf)
            m.handle_event(esc)
            self.assertEqual(m.mode, "menu")
        m.open_settings()
        m.draw(surf)
        m.handle_event(esc)
        m.open_instructions()
        m.draw(surf)
        m.handle_event(esc)
        self.assertEqual(m.mode, "menu")
        m.quick_race()
        if not HAVE_RACING:
            self.assertEqual(m.mode, "menu")
            self.assertIn("Racing Screen", m.message)
        pygame.quit()


if __name__ == "__main__":
    unittest.main()
