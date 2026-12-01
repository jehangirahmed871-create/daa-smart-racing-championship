"""Main Menu: the entry point that ties every screen together.

    python main.py            (or python -m gui.menu)

Menu items (Section 2.1):
  Start Championship   the three circuits in order on the Racing Screen; when
                       you come back, the results are recorded in the season and
                       the Championship Dashboard opens
  Quick Race           one race on the selected circuit
  Track Explorer       Member 1's Route Planner (RoutePlannerScreen) on the
                       selected circuit
  Algorithm Lab        step through every algorithm on the selected circuit
  Championship Dashboard   results, standings (Merge/Quick/Heap Sort), top-k
  Instructions / Settings  (circuit, laps, dashboard sort method)

Every sub-screen exposes handle_event(event) -> "back" | None and
draw(surface) (+ optional update(dt)); this loop owns the window.  The Racing
Screen is Member 2's gui/racing.py; if it is not installed on this branch the
menu says so instead of crashing.
"""
from __future__ import annotations

import json
import os
import sys
from typing import List, Optional

import pygame

from championship.scoring import Season, from_round_rows
from graph import Navigator, loadGraph
from gui import ui
from gui.algorithm_lab import AlgorithmLabScreen
from gui.dashboard import DashboardScreen
from gui.dashboard_state import ENGINE_NAMES, METHODS, DashboardState
from gui.lab_state import LabState
from gui.route_planner import RoutePlannerScreen
from trackgen.circuits import CIRCUIT_FILES

SIZE = (1180, 760)

try:                                     # Member 2's Racing Screen (optional here)
    from gui.racing import RacingScreen  # type: ignore
    HAVE_RACING = True
except Exception:                        # pragma: no cover - depends on the branch
    RacingScreen = None
    HAVE_RACING = False

INSTRUCTIONS = [
    "GOAL  Win the championship: race the three circuits, score points, top the standings.",
    "RACE  Drive every checkpoint in order (1..10), cross Finish, return to Start for the next lap.",
    "      Shortcuts (purple, one-way) save distance but are harder. Roads can close mid-race;",
    "      the router recalculates. Refuel at yellow squares, collect nitro at cyan diamonds.",
    "POINTS  25 18 15 12 10 8 6 4 2 1 for places 1-10; DNF scores 0. No bonus points.",
    "TIES  more wins, then lower sum of positions, then faster best lap, then lower racer ID.",
    "TRACK EXPLORER  click start + destination, compare routes, close roads (right-click).",
    "ALGORITHM LAB  step through BFS, DFS, Dijkstra, A*, DP, greedy, event heap, Kruskal,",
    "      backtracking, Merge/Quick/Heap Sort and top-k on the current circuit.",
    "DASHBOARD  M changes the sort method, +/- changes k, D/S load demo seasons.",
    "",
    "Press ESC or ENTER to return.",
]


def load_circuit(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class MainMenu:
    def __init__(self, circuit_paths: Optional[List[str]] = None, size=SIZE):
        self.size = size
        self.paths = [p for p in (circuit_paths or CIRCUIT_FILES) if os.path.exists(p)]
        self.circuits = [load_circuit(p) for p in self.paths]
        self.circuit_index = 0
        self.laps = 2
        self.season = Season(dict(ENGINE_NAMES), "No races yet")
        self.dashboard = DashboardState(self.season)
        self.items = [
            ("Start Championship", self.start_championship),
            ("Quick Race", self.quick_race),
            ("Track Explorer / Route Planner", self.open_planner),
            ("Algorithm Lab", self.open_lab),
            ("Championship Dashboard", self.open_dashboard),
            ("Instructions", self.open_instructions),
            ("Settings", self.open_settings),
            ("Quit", self.quit),
        ]
        self.selected = 0
        self.screen_obj = None          # active sub-screen (None = menu)
        self.mode = "menu"              # menu | screen | instructions | settings
        self.racing_kind = None         # "championship" | "quick"
        self.message = "" if HAVE_RACING else \
            "Racing Screen (Member 2) is not on this branch yet: races are disabled."
        self.settings_row = 0
        self.running = True

    # ---- helpers ---------------------------------------------------------
    @property
    def circuit(self) -> dict:
        return self.circuits[self.circuit_index]

    def circuit_name(self, i=None) -> str:
        i = self.circuit_index if i is None else i
        return self.circuits[i].get("name", os.path.basename(self.paths[i]))

    def nav(self) -> Navigator:
        return Navigator(loadGraph(self.circuit))

    def button_rects(self):
        W, H = self.size
        w, h = 460, 50
        x = (W - w) // 2
        y0 = 188
        return [pygame.Rect(x, y0 + i * (h + 8), w, h) for i in range(len(self.items))]

    # ---- actions ------------------------------------------------------------
    def start_championship(self):
        if not HAVE_RACING:
            self.message = "Championship needs the Racing Screen (Member 2's gui/racing.py)."
            return
        self.racing_kind = "championship"
        self.season = Season(dict(ENGINE_NAMES), "Championship")
        self.screen_obj = RacingScreen(self.circuits[0], self.size, laps=self.laps,
                                       following_circuits=tuple(self.circuits[1:]))
        self.mode = "screen"

    def quick_race(self):
        if not HAVE_RACING:
            self.message = "Quick Race needs the Racing Screen (Member 2's gui/racing.py)."
            return
        self.racing_kind = "quick"
        self.screen_obj = RacingScreen(self.circuit, self.size, laps=self.laps)
        self.mode = "screen"

    def open_planner(self):
        self.racing_kind = None
        self.screen_obj = RoutePlannerScreen(self.nav(), self.size)
        self.mode = "screen"

    def open_lab(self):
        self.racing_kind = None
        entries = self.season.entries() if self.season.races else None
        self.screen_obj = AlgorithmLabScreen(LabState(self.nav(), self.circuit, entries), self.size)
        self.mode = "screen"

    def open_dashboard(self):
        self.racing_kind = None
        self.dashboard.set_season(self.season)
        self.screen_obj = DashboardScreen(self.dashboard, self.size, self.paths, self.laps,
                                          on_season=self._set_season)
        self.mode = "screen"

    def open_instructions(self):
        self.mode = "instructions"

    def open_settings(self):
        self.mode = "settings"
        self.settings_row = 0

    def quit(self):
        self.running = False

    def _set_season(self, season):
        self.season = season

    # ---- results from the Racing Screen -------------------------------------
    def harvest_results(self, racing) -> int:
        """Copy classified results out of the Racing Screen into our Season.
        Returns the number of races recorded."""
        champ = getattr(racing, "championship", None)
        rounds = getattr(champ, "rounds", None) or {}
        names = getattr(sys.modules.get("gui.racing"), "NAMES", None)
        if names:
            self.season.names.update({i: n for i, n in enumerate(names)})
        recorded = 0
        if self.racing_kind == "quick":
            if rounds:
                rid = len(self.season.races) + 1
                rows = list(rounds.values())[-1]
                self.season.record(rid, from_round_rows(
                    [_with_race_id(r, rid) for r in rows]), self.circuit_name())
                recorded = 1
        else:
            for rnd, rows in sorted(rounds.items()):
                self.season.record(rnd, from_round_rows(rows), self.circuit_name(rnd - 1))
                recorded += 1
        return recorded

    def _leave_screen(self):
        obj = self.screen_obj
        self.screen_obj = None
        self.mode = "menu"
        if self.racing_kind and obj is not None:
            n = self.harvest_results(obj)
            self.racing_kind = None
            if n:
                self.message = f"Recorded {n} race(s) in the season."
                self.open_dashboard()
            else:
                self.message = "No completed race to record."

    # ---- event / draw --------------------------------------------------------
    def handle_event(self, ev) -> None:
        if self.mode == "screen":
            if self.screen_obj.handle_event(ev) == "back":
                self._leave_screen()
            return
        if ev.type != pygame.KEYDOWN and ev.type != pygame.MOUSEBUTTONDOWN:
            return
        if self.mode == "instructions":
            if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_RETURN):
                self.mode = "menu"
            return
        if self.mode == "settings":
            self._settings_event(ev)
            return
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_UP:
                self.selected = (self.selected - 1) % len(self.items)
            elif ev.key == pygame.K_DOWN:
                self.selected = (self.selected + 1) % len(self.items)
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self.items[self.selected][1]()
            elif ev.key == pygame.K_LEFT:
                self.circuit_index = (self.circuit_index - 1) % len(self.circuits)
            elif ev.key == pygame.K_RIGHT:
                self.circuit_index = (self.circuit_index + 1) % len(self.circuits)
            elif ev.key == pygame.K_ESCAPE:
                self.quit()
        elif ev.button == 1:
            for i, r in enumerate(self.button_rects()):
                if r.collidepoint(ev.pos):
                    self.selected = i
                    self.items[i][1]()

    def _settings_event(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_RETURN):
            self.mode = "menu"
        elif ev.key == pygame.K_UP:
            self.settings_row = (self.settings_row - 1) % 3
        elif ev.key == pygame.K_DOWN:
            self.settings_row = (self.settings_row + 1) % 3
        elif ev.key in (pygame.K_LEFT, pygame.K_RIGHT):
            d = 1 if ev.key == pygame.K_RIGHT else -1
            if self.settings_row == 0:
                self.circuit_index = (self.circuit_index + d) % len(self.circuits)
            elif self.settings_row == 1:
                self.laps = max(1, min(3, self.laps + d))
            else:
                m = METHODS.index(self.dashboard.method)
                self.dashboard.method = METHODS[(m + d) % len(METHODS)]
                self.dashboard.refresh()

    def update(self, dt: float) -> None:
        if self.mode == "screen" and hasattr(self.screen_obj, "update"):
            self.screen_obj.update(dt)

    def draw(self, surf) -> None:
        if self.mode == "screen":
            self.screen_obj.draw(surf)
            return
        W, H = self.size
        surf.fill(ui.BG)
        ui.text(surf, "SMART RACING CHAMPIONSHIP", (W // 2, 70), 64, ui.TEXT, center=True)
        ui.text(surf, "The Algorithmic Racing Challenge", (W // 2, 116), 28, ui.DIM, center=True)
        ui.text(surf, f"< {self.circuit_name()} >    laps {self.laps}    "
                f"({self.circuit_index + 1}/{len(self.circuits)}, LEFT/RIGHT to change)",
                (W // 2, 160), 24, ui.ACCENT, center=True)
        if self.mode == "instructions":
            self._draw_instructions(surf)
        elif self.mode == "settings":
            self._draw_settings(surf)
        else:
            for i, (r, (label, _)) in enumerate(zip(self.button_rects(), self.items)):
                enabled = HAVE_RACING or label not in ("Start Championship", "Quick Race")
                ui.Button(r, label, None, enabled).draw(surf, i == self.selected)
        ui.text(surf, self.message, (W // 2, H - 52), 22, ui.WARN, center=True)
        ui.text(surf, "UP/DOWN + ENTER or click   LEFT/RIGHT circuit   ESC quit",
                (W // 2, H - 24), 20, ui.DIM, center=True)

    def _draw_instructions(self, surf):
        box = pygame.Rect(90, 190, self.size[0] - 180, 480)
        ui.panel(surf, box)
        y = box.y + 20
        for line in INSTRUCTIONS:
            ui.text(surf, line, (box.x + 24, y), 23)
            y += 34

    def _draw_settings(self, surf):
        box = pygame.Rect(260, 220, self.size[0] - 520, 240)
        ui.panel(surf, box)
        rows = [f"Circuit:  {self.circuit_name()}", f"Laps:  {self.laps}",
                f"Dashboard ranking:  {self.dashboard.method.upper()} SORT"]
        for i, r in enumerate(rows):
            col = ui.ACCENT if i == self.settings_row else ui.TEXT
            ui.text(surf, ("> " if i == self.settings_row else "  ") + r,
                    (box.x + 30, box.y + 30 + i * 50), 30, col)
        ui.text(surf, "UP/DOWN row, LEFT/RIGHT change, ENTER done", (box.x + 30, box.bottom - 40),
                20, ui.DIM)

    def run(self):
        pygame.init()
        screen = pygame.display.set_mode(self.size)
        pygame.display.set_caption("Smart Racing Championship")
        clock = pygame.time.Clock()
        while self.running:
            dt = clock.tick(30) / 1000.0
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    if self.mode == "screen":
                        self._leave_screen()
                    self.running = False
                    break
                self.handle_event(ev)
            self.update(dt)
            self.draw(screen)
            pygame.display.flip()
        pygame.quit()


def _with_race_id(row, rid):
    try:
        from dataclasses import replace
        return replace(row, race_id=rid)
    except Exception:
        return row


def main():
    MainMenu().run()


if __name__ == "__main__":
    main()
