import json
from pathlib import Path
import unittest

from race.grid import GridRace


DATA = Path(__file__).resolve().parents[1] / "data" / "harbor_loop.json"


class InteractiveRaceTests(unittest.TestCase):
    def test_player_road_and_pit_commands_with_shared_opponents(self):
        grid = GridRace(json.loads(DATA.read_text()), manual_player=True)
        grid.step()
        self.assertTrue(grid.awaiting_player)
        with self.assertRaises(ValueError):
            grid.choose_road(1)
        grid.choose_road(0)
        self.assertFalse(grid.awaiting_player)
        while not grid.awaiting_player:
            grid.step()
        self.assertEqual(grid.cars[0].current_vertex, 1)
        self.assertEqual(grid.now, 5)
        self.assertEqual(grid.cars[1].current_vertex, 1)
        grid.player_nitro()
        self.assertEqual(grid.cars[0].nitro_charges, 0)
        grid.cars[0].current_vertex = 4
        grid.cars[0].fuel_ticks = 500
        grid.player_refuel()
        while not grid.awaiting_player:
            grid.step()
        self.assertEqual(grid.cars[0].fuel_ticks, 900)

    def test_player_can_wait_for_a_blocked_road_to_reopen(self):
        data = json.loads(DATA.read_text())
        data["events"] = [dict(at=0, kind="road_blockage", target=0, duration=3)]
        grid = GridRace(data, manual_player=True)
        grid.step()
        self.assertTrue(grid.awaiting_player)
        grid.player_wait()
        while not grid.awaiting_player:
            grid.step()
        self.assertEqual(grid.now, 3)
        self.assertFalse(grid.nav.graph.edge(0).is_blocked)
        grid.choose_road(0)


class RacingScreenTests(unittest.TestCase):
    def test_screen_draws_and_accepts_keyboard(self):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        from gui.racing import RacingScreen

        pygame.init()
        screen = RacingScreen(json.loads(DATA.read_text()))
        surface = pygame.Surface(screen.size)
        screen.draw(surface)
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        self.assertFalse(screen.grid.awaiting_player)
        screen.update(2)
        screen.draw(surface)
        self.assertEqual(screen.grid.cars[0].current_vertex, 1)
