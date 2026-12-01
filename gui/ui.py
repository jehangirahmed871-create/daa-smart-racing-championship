"""Small shared pygame helpers for the Member 3 screens (menu, dashboard, lab)."""
from __future__ import annotations

import math
from typing import Dict, Tuple

import pygame

BG = (16, 20, 28)
PANEL = (22, 27, 38)
PANEL_HI = (36, 44, 62)
TEXT = (225, 230, 240)
DIM = (140, 150, 168)
ACCENT = (80, 175, 255)
GOOD = (70, 225, 140)
WARN = (255, 210, 80)
BAD = (235, 90, 90)
EDGE = (88, 99, 120)
SHORTCUT = (160, 130, 255)

VERTEX_COLORS = {
    "Start": (60, 200, 100), "Finish": (240, 240, 240), "Checkpoint": (80, 160, 255),
    "FuelStation": (250, 210, 60), "NitroPickup": (60, 220, 230), "DeadEnd": (150, 150, 150),
    "Intersection": (140, 150, 170),
}

_fonts: Dict[int, "pygame.font.Font"] = {}


def font(size: int):
    if size not in _fonts:
        _fonts[size] = pygame.font.Font(None, size)
    return _fonts[size]


def text(surf, s, pos, size=22, color=TEXT, center=False):
    img = font(size).render(str(s), True, color)
    r = img.get_rect()
    if center:
        r.center = pos
    else:
        r.topleft = pos
    surf.blit(img, r)
    return r


def panel(surf, rect, color=PANEL, radius=8):
    pygame.draw.rect(surf, color, rect, border_radius=radius)


def fit_transform(points, rect: pygame.Rect, margin: int = 40):
    """Return f(x, y) -> screen point fitting all points into rect."""
    pts = list(points)
    if not pts:
        return lambda x, y: rect.center
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    r = rect.inflate(-2 * margin, -2 * margin)
    w = max(max(xs) - min(xs), 1e-9)
    h = max(max(ys) - min(ys), 1e-9)
    s = min(r.width / w, r.height / h)
    ox = r.centerx - s * (min(xs) + w / 2)
    oy = r.centery - s * (min(ys) + h / 2)
    return lambda x, y: (int(ox + s * x), int(oy + s * y))


def arrow(surf, color, a, b, size=7):
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    pts = [(mx + size * math.cos(ang), my + size * math.sin(ang)),
           (mx + size * math.cos(ang + 2.5), my + size * math.sin(ang + 2.5)),
           (mx + size * math.cos(ang - 2.5), my + size * math.sin(ang - 2.5))]
    pygame.draw.polygon(surf, color, pts)


def draw_vertex(surf, v, p, scale=1.0, dim=False):
    col = VERTEX_COLORS.get(v.type, (140, 150, 170))
    if getattr(v, "active", True) is False:
        col = tuple(c // 3 for c in col)
    if dim:
        col = tuple(int(c * 0.45) for c in col)
    r = int(9 * scale)
    if v.type in ("FuelStation",):
        rect = pygame.Rect(0, 0, 2 * r, 2 * r)
        rect.center = p
        pygame.draw.rect(surf, col, rect)
    elif v.type == "NitroPickup":
        pygame.draw.polygon(surf, col, [(p[0], p[1] - r), (p[0] + r, p[1]),
                                        (p[0], p[1] + r), (p[0] - r, p[1])])
    elif v.type in ("Start", "Finish", "Checkpoint") or v.checkpoint_order:
        pygame.draw.circle(surf, col, p, r + 1)
        if v.checkpoint_order:
            text(surf, v.checkpoint_order, p, 17, (10, 15, 30), center=True)
        elif v.type == "Finish":
            pygame.draw.circle(surf, (20, 20, 20), p, max(2, r // 2))
    elif v.type == "DeadEnd":
        pygame.draw.circle(surf, col, p, r - 2)
        pygame.draw.line(surf, (60, 60, 60), (p[0] - 4, p[1] - 4), (p[0] + 4, p[1] + 4), 2)
        pygame.draw.line(surf, (60, 60, 60), (p[0] - 4, p[1] + 4), (p[0] + 4, p[1] - 4), 2)
    else:
        pygame.draw.circle(surf, col, p, max(3, r - 4))


def draw_track(surf, graph, xf, edge_color=None, width=2):
    """Plain track drawing: roads (shortcuts dashed purple, one-way arrows)."""
    for e in graph.edges.values():
        a = xf(graph.vertices[e.frm].x, graph.vertices[e.frm].y)
        b = xf(graph.vertices[e.to].x, graph.vertices[e.to].y)
        col = edge_color(e) if edge_color else None
        if col is None:
            col = BAD if e.is_blocked else (SHORTCUT if e.is_shortcut else
                                            ((200, 130, 60) if e.status == "Restricted" else EDGE))
        pygame.draw.line(surf, col, a, b, width)
        if e.directed:
            arrow(surf, col, a, b)


class Button:
    def __init__(self, rect, label, action, enabled=True, hint=""):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.action = action
        self.enabled = enabled
        self.hint = hint

    def draw(self, surf, selected=False):
        col = PANEL_HI if selected else PANEL
        panel(surf, self.rect, col, 10)
        if selected:
            pygame.draw.rect(surf, ACCENT, self.rect, 2, border_radius=10)
        text(surf, self.label, self.rect.center, 30, TEXT if self.enabled else DIM, center=True)
