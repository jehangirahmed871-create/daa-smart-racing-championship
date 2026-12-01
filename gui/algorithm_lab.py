"""Algorithm Lab / Visualization screen (pygame).

Steps through the SAME implementations used in gameplay (see gui/lab_state.py)
on the current circuit and shows their counters.

Keys: UP/DOWN choose algorithm   SPACE play/pause   N or RIGHT one step
      E run to the end            R reset            [ ] slower / faster
      P cycle preset (Dijkstra/A*/lap)   ESC back
Mouse (graph algorithms): left-click a vertex = source, right-click = target.
"""
from __future__ import annotations

from typing import Optional

import pygame

from gui import ui
from gui.lab_state import LabState

LIST_W = 270
INFO_W = 330
PRESETS = ("Balanced", "Speed", "Economy", "Safety")


class AlgorithmLabScreen:
    def __init__(self, state: LabState, size=(1180, 760)):
        self.state = state
        self.size = size

    @property
    def map_rect(self):
        W, H = self.size
        return pygame.Rect(LIST_W, 0, W - LIST_W - INFO_W, H)

    def _xf(self):
        g = self.state.graph
        return ui.fit_transform([(v.x, v.y) for v in g.vertices.values()], self.map_rect, 46)

    def _pick_vertex(self, pos) -> Optional[int]:
        xf = self._xf()
        best, bd = None, 16
        for v in self.state.graph.vertices.values():
            p = xf(v.x, v.y)
            d = ((p[0] - pos[0]) ** 2 + (p[1] - pos[1]) ** 2) ** 0.5
            if d <= bd:
                best, bd = v.id, d
        return best

    def update(self, dt: float) -> None:
        self.state.update(dt)

    def handle_event(self, ev) -> Optional[str]:
        st = self.state
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE:
                return "back"
            if k == pygame.K_UP:
                st.move(-1)
            elif k == pygame.K_DOWN:
                st.move(+1)
            elif k == pygame.K_SPACE:
                st.toggle_play()
            elif k in (pygame.K_n, pygame.K_RIGHT):
                st.playing = False
                st.step()
            elif k == pygame.K_e:
                st.run_to_end()
            elif k == pygame.K_r:
                st.reset()
            elif k == pygame.K_RIGHTBRACKET:
                st.faster()
            elif k == pygame.K_LEFTBRACKET:
                st.slower()
            elif k == pygame.K_p:
                st.preset = PRESETS[(PRESETS.index(st.preset) + 1) % len(PRESETS)]
                st.reset()
        elif ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.pos[0] < LIST_W:
                idx = (ev.pos[1] - 70) // 26
                if 0 <= idx < len(st.algorithms):
                    st.select(idx)
            elif self.map_rect.collidepoint(ev.pos) and st.algo.kind == "graph":
                v = self._pick_vertex(ev.pos)
                if v is not None:
                    if ev.button == 1:
                        st.set_endpoints(src=v)
                    elif ev.button == 3:
                        st.set_endpoints(dst=v)
        return None

    # ------------------------------------------------------------------
    def draw(self, surf) -> None:
        st = self.state
        W, H = self.size
        surf.fill(ui.BG)
        self._draw_list(surf)
        mr = self.map_rect
        pygame.draw.rect(surf, (24, 29, 40), mr)
        kind = st.algo.kind
        if st.error:
            ui.text(surf, st.error, (mr.x + 20, mr.y + 20), 22, ui.WARN)
        if kind in ("graph", "mst", "knapsack", "events"):
            self._draw_graph(surf)
        elif kind == "generator":
            self._draw_generator(surf)
        elif kind == "array":
            self._draw_array(surf)
        self._draw_info(surf)

    def _draw_list(self, surf):
        st = self.state
        ui.panel(surf, pygame.Rect(0, 0, LIST_W, self.size[1]), ui.PANEL, 0)
        ui.text(surf, "ALGORITHM LAB", (14, 14), 32)
        ui.text(surf, "same code as gameplay", (14, 44), 19, ui.DIM)
        y = 70
        owner = None
        for i, a in enumerate(st.algorithms):
            sel = i == st.index
            if sel:
                pygame.draw.rect(surf, ui.PANEL_HI, (4, y - 2, LIST_W - 8, 24), border_radius=4)
            col = ui.TEXT if a.available else ui.DIM
            tag = {"Member 1": "M1", "Member 2": "M2", "Member 3": "M3"}[a.owner]
            ui.text(surf, f"{tag}  {a.label}", (12, y + 2), 20, ui.ACCENT if sel else col)
            y += 26

    def _draw_graph(self, surf):
        st = self.state
        g = st.graph
        xf = self._xf()
        path = set(st.path_edges)

        def edge_color(e):
            if e.id in path:
                return ui.GOOD
            if e.id == st.current_edge:
                return ui.WARN
            if e.id in st.rejected_edges:
                return (150, 60, 60)
            if e.id in st.active_edges:
                return ui.ACCENT
            return None

        ui.draw_track(surf, g, xf, edge_color, 2)
        for eid in path | st.active_edges:
            e = g.edges.get(eid)
            if e is None:
                continue
            a = xf(g.vertices[e.frm].x, g.vertices[e.frm].y)
            b = xf(g.vertices[e.to].x, g.vertices[e.to].y)
            pygame.draw.line(surf, ui.GOOD if eid in path else ui.ACCENT, a, b, 5 if eid in path else 3)
        for v in g.vertices.values():
            p = xf(v.x, v.y)
            ui.draw_vertex(surf, v, p)
            if v.id in st.expanded:
                pygame.draw.circle(surf, ui.ACCENT, p, 13, 2)
            elif v.id in st.discovered:
                pygame.draw.circle(surf, (90, 110, 140), p, 13, 1)
            if v.id == st.current_vertex:
                pygame.draw.circle(surf, ui.WARN, p, 16, 3)
        if st.algo.kind == "graph":
            for vid, colr, lab in ((st.src, ui.GOOD, "SRC"), (st.dst, ui.BAD, "DST")):
                if vid is not None and vid in g.vertices:
                    v = g.vertices[vid]
                    p = xf(v.x, v.y)
                    pygame.draw.circle(surf, colr, p, 19, 2)
                    ui.text(surf, lab, (p[0] - 14, p[1] - 34), 18, colr)

    def _draw_generator(self, surf):
        st = self.state
        pts = st.gen_points
        if not pts:
            ui.text(surf, "Press SPACE or N: places points, builds candidate roads, Kruskal MST,",
                    (self.map_rect.x + 20, 60), 20, ui.DIM)
            ui.text(surf, "lap loop, shortcuts, then backtracking placement + validation.",
                    (self.map_rect.x + 20, 84), 20, ui.DIM)
            return
        xf = ui.fit_transform(pts.values(), self.map_rect, 46)
        for u, v in st.gen_candidates:
            pygame.draw.line(surf, (50, 56, 70), xf(*pts[u]), xf(*pts[v]), 1)
        for u, v in st.gen_tree:
            pygame.draw.line(surf, ui.ACCENT, xf(*pts[u]), xf(*pts[v]), 3)
        lap = st.gen_lap
        for a, b in zip(lap, lap[1:] + lap[:1]):
            pygame.draw.line(surf, ui.GOOD, xf(*pts[a]), xf(*pts[b]), 2)
        for u, v, kind in st.gen_extra:
            pygame.draw.line(surf, ui.SHORTCUT if kind == "shortcut" else ui.WARN,
                             xf(*pts[u]), xf(*pts[v]), 3)
        for vid, p in pts.items():
            pygame.draw.circle(surf, (150, 160, 180), xf(*p), 4)
        for vid, var in st.gen_marks.items():
            p = xf(*pts[vid])
            if var.startswith("cp"):
                pygame.draw.circle(surf, ui.VERTEX_COLORS["Checkpoint"], p, 10)
                ui.text(surf, var[2:], p, 17, (10, 15, 30), center=True)
            elif var.startswith("station"):
                r = pygame.Rect(0, 0, 16, 16)
                r.center = p
                pygame.draw.rect(surf, ui.VERTEX_COLORS["FuelStation"], r)
            elif var == "finish":
                pygame.draw.circle(surf, (240, 240, 240), p, 10)
            elif var.startswith("pickup"):
                pygame.draw.circle(surf, ui.VERTEX_COLORS["NitroPickup"], p, 8)
            elif var == "deadend":
                pygame.draw.circle(surf, ui.BAD, p, 8)
        if lap:
            pygame.draw.circle(surf, ui.VERTEX_COLORS["Start"], xf(*pts[lap[0]]), 10)
        last = st.last or {}
        if last.get("vertex") in pts:
            pygame.draw.circle(surf, ui.WARN, xf(*pts[last["vertex"]]), 15, 3)

    def _draw_array(self, surf):
        st = self.state
        mr = self.map_rect
        arr = st.array
        pts = {e.racer_id: e.total_points for e in st.entries}
        n = max(1, len(arr))
        bw = min(48, (mr.width - 60) // n)
        maxp = max(pts.values()) or 1
        base = mr.bottom - 120
        ui.text(surf, "standings array (racer ids), bar = championship points",
                (mr.x + 20, 20), 21, ui.DIM)
        for i, rid in enumerate(arr):
            h = int((mr.height - 240) * pts.get(rid, 0) / maxp) + 6
            x = mr.x + 30 + i * bw
            col = ui.WARN if i in st.highlight else ui.ACCENT
            pygame.draw.rect(surf, col, (x, base - h, bw - 6, h), border_radius=3)
            ui.text(surf, rid, (x + bw // 2 - 4, base + 6), 22)
            ui.text(surf, pts.get(rid, 0), (x + 2, base - h - 20), 18, ui.DIM)
        ui.text(surf, "Order: points, wins, lower position sum, faster best lap, lower racer id",
                (mr.x + 20, mr.bottom - 70), 19, ui.DIM)
        if st.demo_entries:
            ui.text(surf, "Demo standings: racers 3 and 7 are tied on everything except their id.",
                    (mr.x + 20, mr.bottom - 48), 19, ui.DIM)

    def _draw_info(self, surf):
        st = self.state
        W, H = self.size
        x0 = W - INFO_W
        ui.panel(surf, pygame.Rect(x0, 0, INFO_W, H), ui.PANEL, 0)
        x = x0 + 14
        ui.text(surf, st.algo.label, (x, 14), 26, ui.ACCENT)
        ui.text(surf, f"{st.algo.owner}   preset {st.preset}", (x, 40), 19, ui.DIM)
        state = "DONE" if st.done else ("PLAYING" if st.playing else "PAUSED")
        ui.text(surf, f"{state}   speed {st.speed:.0f} steps/s", (x, 62), 20,
                ui.GOOD if st.done else ui.TEXT)
        y = 92
        ui.text(surf, "COUNTERS", (x, y), 21, ui.ACCENT)
        y += 22
        for k, v in st.counters().items():
            if isinstance(v, float):
                v = f"{v:.3f}"
            ui.text(surf, f"{k}: {v}", (x, y), 19)
            y += 19
            if y > 330:
                break
        y = max(y + 8, 340)
        ui.text(surf, "RESULT", (x, y), 21, ui.ACCENT)
        y += 22
        res = st.result_text()
        for i in range(0, min(len(res), 120), 38):
            ui.text(surf, res[i:i + 38], (x, y), 19)
            y += 19
        y += 8
        ui.text(surf, "STEP LOG", (x, y), 21, ui.ACCENT)
        y += 22
        for line in st.log[-(max(1, (H - 90 - y) // 17)):]:
            ui.text(surf, line[:44], (x, y), 17, ui.DIM)
            y += 17
        helps = ["UP/DOWN algorithm  SPACE play  N step", "E to end  R reset  [ ] speed  P preset",
                 "click: source  right-click: target  ESC"]
        for i, h in enumerate(helps):
            ui.text(surf, h, (x, H - 62 + i * 19), 17, ui.DIM)

    def run(self, screen=None):
        pygame.init()
        screen = screen or pygame.display.set_mode(self.size)
        clock = pygame.time.Clock()
        while True:
            dt = clock.tick(30) / 1000.0
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT or self.handle_event(ev) == "back":
                    return
            self.update(dt)
            self.draw(screen)
            pygame.display.flip()
