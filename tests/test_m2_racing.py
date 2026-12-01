import json
from pathlib import Path
import unittest

from race import CHAMPIONSHIP_CIRCUITS
from race.grid import GridRace
from race.standings import ranking_key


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

    def test_wait_with_an_open_route_keeps_the_player_in_the_race(self):
        data = json.loads(DATA.read_text())
        data["events"] = []
        grid = GridRace(data, manual_player=True)
        grid.step()
        with self.assertRaisesRegex(ValueError, "No change to wait for"):
            grid.player_wait()
        self.assertTrue(grid.awaiting_player)
        self.assertIsNone(grid.cars[0].result)
        grid.choose_road(0)

    def test_player_can_wait_out_a_boost_that_makes_the_next_road_unaffordable(self):
        data = json.loads(DATA.read_text())
        data["events"] = []
        data["edges"][0].update(baseTime=4, fuelCost=65, difficulty=1)
        grid = GridRace(data, manual_player=True)
        grid.step()
        grid.player_nitro()
        with self.assertRaisesRegex(ValueError, "Insufficient fuel"):
            grid.choose_road(0)
        grid.player_wait()
        while not grid.awaiting_player:
            grid.step()
        self.assertEqual(grid.now, 4)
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

    def test_keyboard_race_and_standings_across_all_three_circuits(self):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        from gui.racing import RacingScreen

        pygame.init()
        first, *following = [json.loads(path.read_text(encoding="utf-8"))
                             for path in CHAMPIONSHIP_CIRCUITS]
        screen = RacingScreen(first, laps=1, following_circuits=following)
        surface = pygame.Surface(screen.size)

        def press(key):
            screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key))

        press(pygame.K_k)
        self.assertEqual(len(screen.leaders), 4)
        for number in range(1, 4):
            self.assertEqual(screen.round_number, number)
            self.assertEqual(sum(e.total_points for e in screen.leaders), 70 * (number - 1))
            for _ in range(100):
                if screen.grid.complete:
                    break
                if screen.grid.awaiting_player:
                    car = screen.grid.cars[0]
                    choice = car.decide(screen.grid.nav)
                    if choice.purchase:
                        press(pygame.K_r)
                    elif choice.edge is None:
                        press(pygame.K_w)
                    else:
                        target = [edge.id for edge in screen.choices()].index(choice.edge)
                        while screen.selected % len(screen.choices()) != target:
                            press(pygame.K_RIGHT)
                        press(pygame.K_RETURN)
                    self.assertFalse(screen.grid.awaiting_player, screen.message)
                screen.update(100)
                expected = sorted(screen.championship.project(number, screen.grid),
                                  key=ranking_key, reverse=True)
                self.assertEqual(screen.leaders, expected)
            self.assertTrue(screen.grid.complete)
            self.assertTrue(all(row.status == "finished" for row in screen.round_results))
            self.assertEqual(sum(e.total_points for e in screen.leaders), 70 * number)
            screen.draw(surface)
            screen.update(100)
            press(pygame.K_RETURN)
        self.assertIn("wins the championship", screen.message)
        self.assertEqual(len(screen.championship.rounds), 3)
