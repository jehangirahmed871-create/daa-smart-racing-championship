"""Championship Dashboard screen (pygame): results, standings, top-k.

Embeddable like every screen: handle_event(ev) -> "back" | None, draw(surface).
Keys: M cycle sort method (Merge / Quick / Heap)   + / - change k
      D demo season with the race engine (headless, 3 circuits)
      S synthetic 10-racer demo season           ESC back to the menu
"""
from __future__ import annotations

from typing import Callable, Optional

import pygame

from gui import ui
from gui.dashboard_state import DashboardState, demo_engine_season, demo_synthetic_season


class DashboardScreen:
    def __init__(self, state: DashboardState, size=(1180, 760), circuit_paths=(), laps=2,
                 on_season: Optional[Callable] = None):
        self.state = state
        self.size = size
        self.circuit_paths = list(circuit_paths)
        self.laps = laps
        self.on_season = on_season

    def handle_event(self, ev) -> Optional[str]:
        st = self.state
        if ev.type != pygame.KEYDOWN:
            return None
        if ev.key == pygame.K_ESCAPE:
            return "back"
        if ev.key == pygame.K_m:
            st.cycle_method()
        elif ev.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS, pygame.K_RIGHT):
            st.change_k(+1)
        elif ev.key in (pygame.K_MINUS, pygame.K_KP_MINUS, pygame.K_LEFT):
            st.change_k(-1)
        elif ev.key == pygame.K_s:
            st.set_season(demo_synthetic_season())
            st.message = "Loaded the synthetic 10-racer demo season."
            self._notify()
        elif ev.key == pygame.K_d:
            season = demo_engine_season(self.circuit_paths, self.laps)
            if season is None:
                st.message = "Race engine (Member 2) not available on this branch - press S."
            else:
                st.set_season(season)
                st.message = f"Ran {len(season.races)} headless races with the race engine."
                self._notify()
        return None

    def _notify(self):
        if self.on_season:
            self.on_season(self.state.season)

    # ------------------------------------------------------------------
    def draw(self, surf) -> None:
        st = self.state
        W, H = self.size
        surf.fill(ui.BG)
        ui.text(surf, "CHAMPIONSHIP DASHBOARD", (24, 16), 40)
        ui.text(surf, f"{st.season.name}  -  {len(st.season.races)} race(s), "
                f"{len(st.entries)} racers", (26, 52), 22, ui.DIM)

        # standings ------------------------------------------------------
        left = pygame.Rect(16, 82, 700, H - 140)
        ui.panel(surf, left)
        ui.text(surf, f"STANDINGS  (ranked by {st.method.upper()} SORT)", (32, 92), 26, ui.ACCENT)
        agree = "Merge, Quick and Heap Sort agree" if st.agree else "SORTS DISAGREE!"
        ui.text(surf, agree, (420, 95), 20, ui.GOOD if st.agree else ui.BAD)
        cols = [("pos", 32), ("racer", 80), ("name", 135), ("points", 300), ("wins", 375),
                ("posSum", 435), ("bestLap", 520), ("races", 625)]
        y = 124
        for name, x in cols:
            ui.text(surf, name, (x, y), 20, ui.DIM)
        y += 22
        ties = {b for _, b in st.tie_break_pairs()}
        for row in st.standings_rows()[:22]:
            col = ui.WARN if row["racer"] in ties else ui.TEXT
            for name, x in cols:
                ui.text(surf, row[name], (x, y), 21, col)
            y += 22
        if ties:
            ui.text(surf, "yellow = placed by the final racer-ID tie-break", (32, y + 6), 18, ui.WARN)
        ms = st.stats
        yy = left.bottom - 66
        for i, m in enumerate(("merge", "quick", "heap")):
            s = ms[m]
            ui.text(surf, f"{m:>5}: {s['comparisons']:>4} comparisons  "
                    f"{s['timeMs']:.3f} ms", (32, yy + i * 20), 19,
                    ui.ACCENT if m == st.method else ui.DIM)

        # top-k ---------------------------------------------------------------
        right = pygame.Rect(732, 82, W - 748, 250)
        ui.panel(surf, right)
        ui.text(surf, f"TOP-{st.k} (size-k heap)", (748, 92), 26, ui.ACCENT)
        y = 124
        for i, e in enumerate(st.topk, 1):
            ui.text(surf, f"{i}. {st.season.name_of(e.racer_id)}  {e.total_points} pts",
                    (748, y), 22)
            y += 22
            if y > right.bottom - 60:
                break
        ts = st.topk_stats
        full = st.stats["merge"]["comparisons"]
        ui.text(surf, f"heap: {ts['comparisons']} comparisons vs full merge sort: {full}",
                (748, right.bottom - 50), 19, ui.DIM)
        ui.text(surf, "matches first k of the full sort" if st.topk_matches else "MISMATCH",
                (748, right.bottom - 28), 19, ui.GOOD if st.topk_matches else ui.BAD)

        # last race --------------------------------------------------------------
        low = pygame.Rect(732, 344, W - 748, H - 402)
        ui.panel(surf, low)
        rid = st.last_race_id
        circ = st.season.circuits.get(rid, "") if rid else ""
        ui.text(surf, f"LAST RACE {rid or '-'}  {circ}", (748, 354), 26, ui.ACCENT)
        y = 384
        for name, x in (("pos", 748), ("name", 790), ("time", 905), ("lap", 980), ("pts", 1050)):
            ui.text(surf, name, (x, y), 19, ui.DIM)
        y += 20
        for r in st.last_race_rows()[:12]:
            ui.text(surf, r["pos"], (748, y), 20)
            ui.text(surf, r["name"][:10], (790, y), 20, ui.BAD if r["status"] != "finished" else ui.TEXT)
            ui.text(surf, r["time"] if r["status"] == "finished" else r["status"], (905, y), 20)
            ui.text(surf, r["lap"], (980, y), 20)
            ui.text(surf, r["points"], (1050, y), 20)
            y += 21
        if not st.last_results:
            ui.text(surf, "No races yet. Race from the menu, or press D / S.", (748, y), 20, ui.DIM)

        ui.text(surf, st.message, (24, H - 52), 21, ui.WARN)
        ui.text(surf, "M sort method   +/- k   D engine demo season   S 10-racer demo   ESC menu",
                (24, H - 28), 20, ui.DIM)

    def run(self, screen=None):
        pygame.init()
        screen = screen or pygame.display.set_mode(self.size)
        clock = pygame.time.Clock()
        while True:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT or self.handle_event(ev) == "back":
                    return
            self.draw(screen)
            pygame.display.flip()
            clock.tick(30)
