"""Playable racing screen backed by the shared four-racer simulation."""
import argparse
import json
import math
from pathlib import Path

import pygame

from championship.topk import top_k
from race import CHAMPIONSHIP_CIRCUITS
from race.grid import GridRace
from race.standings import Championship


COLORS = ((66, 221, 157), (255, 174, 95), (125, 171, 255), (221, 137, 240))
NAMES = ("YOU", "FIXED", "SHORTCUT", "DISTANCE")


class RacingScreen:
    def __init__(self, circuit, size=(1180, 760), laps=2, *, following_circuits=()):
        self.circuits = (circuit, *following_circuits)
        self.championship = Championship()
        self.laps = laps
        self.k = 3
        self.size = size
        self.speed = 4.0  # simulated seconds per real second
        self.fonts = {}
        self._start_round(1)

    def _start_round(self, number):
        self.round_number = number
        circuit = self.circuits[number - 1]
        self.circuit_name = circuit.get("name", "Race")
        self.grid = GridRace(circuit, laps=self.laps, manual_player=True, on_step=self._record)
        self.feed = []
        self.selected = 0
        self.message = "Choose a road with the arrows, then press Enter."
        self.view_time = 0.0
        self.round_results = ()
        self._standings_state = None
        self._fit()
        self.grid.step()
        self._refresh_standings()

    def _refresh_standings(self):
        # A road animation or clock tick by itself cannot change championship rank.
        state = tuple((len(c.lap_times), c.checkpoint_index, c.result) for c in self.grid.cars)
        if state == self._standings_state:
            return
        if self.grid.complete:
            self.round_results = self.championship.record(self.round_number, self.grid)
        self._standings = self.championship.project(self.round_number, self.grid)
        self.leaders = top_k(self._standings, self.k)
        self._standings_state = state
        if self.round_results:
            if self.round_number < len(self.circuits):
                upcoming = self.circuits[self.round_number].get("name", "next circuit")
                self.message = f"Round complete. Press Enter for {upcoming}."
            else:
                winner = self.leaders[0]
                if len(self.circuits) > 1:
                    self.message = f"{NAMES[winner.racer_id]} wins the championship with {winner.total_points} points."
                elif any(row.status == "finished" for row in self.round_results):
                    self.message = f"{NAMES[winner.racer_id]} wins the race."
                else:
                    self.message = "Race complete. All drivers DNF."

    def _record(self, step):
        if step["op"] == "events":
            names = ", ".join(event.kind.replace("_", " ") for event in step["batch"])
            self.feed.append(f"{step['time']:.0f}s  {names}")
        elif step["op"] in ("wait", "DNF", "finished", "refuel", "pickup"):
            racer = NAMES[step["racer"]]
            self.feed.append(f"{step['time']:.0f}s  {racer}  {step['op']}")
        self.feed = self.feed[-5:]

    def _fit(self):
        vertices = list(self.grid.nav.graph.vertices.values())
        xs, ys = [v.x for v in vertices], [v.y for v in vertices]
        width, height = self.size[0] - 350, self.size[1]
        scale = min((width - 130) / max(max(xs) - min(xs), 1),
                    (height - 130) / max(max(ys) - min(ys), 1))
        self.positions = {v.id: (int((v.x - min(xs))*scale + 65),
                                 int((v.y - min(ys))*scale + 65)) for v in vertices}

    def font(self, size):
        if size not in self.fonts:
            self.fonts[size] = pygame.font.Font(None, size)
        return self.fonts[size]

    def label(self, surface, message, x, y, size=22, color=(229, 235, 243)):
        surface.blit(self.font(size).render(message, True, color), (x, y))

    def choices(self):
        car = self.grid.cars[0]
        if not self.grid.awaiting_player or car.result:
            return []
        return sorted((edge for edge, _ in self.grid.nav.graph.neighbors(car.current_vertex)),
                      key=lambda edge: edge.id)

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            return "back"
        if event.type != pygame.KEYDOWN:
            return None
        if event.key == pygame.K_ESCAPE:
            return "back"
        if event.key == pygame.K_k:
            self.k = self.k % len(self._standings) + 1
            self.leaders = top_k(self._standings, self.k)
            return None
        if self.grid.complete:
            self._refresh_standings()
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.round_number < len(self.circuits):
                self._start_round(self.round_number + 1)
            return None
        if event.key == pygame.K_LEFT or event.key == pygame.K_UP:
            self.selected -= 1
        elif event.key == pygame.K_RIGHT or event.key == pygame.K_DOWN:
            self.selected += 1
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            options = self.choices()
            if options:
                try:
                    self.grid.choose_road(options[self.selected % len(options)].id)
                    self.message = "Road selected."
                except ValueError as error:
                    self.message = str(error)
        elif event.key == pygame.K_r and self.grid.awaiting_player:
            try:
                self.grid.player_refuel()
                self.message = "Pit stop in progress."
            except ValueError as error:
                self.message = str(error)
        elif event.key == pygame.K_SPACE and self.grid.awaiting_player:
            try:
                self.grid.player_nitro()
                self.message = "Nitro active for four seconds."
            except ValueError as error:
                self.message = str(error)
        elif event.key == pygame.K_w and self.grid.awaiting_player:
            try:
                self.grid.player_wait()
                if self.grid.cars[0].result:
                    self.message = "No recoverable route."
                else:
                    self.message = "Waiting for a usable road or resource."
            except ValueError as error:
                self.message = str(error)
        elif event.key == pygame.K_TAB:
            self.speed = 2.0 if self.speed == 8.0 else self.speed * 2
        return None

    def update(self, real_seconds):
        target = self.view_time + real_seconds * self.speed
        for _ in range(100):
            if self.grid.awaiting_player or self.grid.complete:
                break
            if self.grid.now > target:
                break
            self.grid.step()
        self.view_time = min(target, self.grid.now)
        if self.grid.awaiting_player:
            self.view_time = self.grid.now
        self._refresh_standings()

    def car_position(self, car):
        action = self.grid.actions.get(car.id)
        start = self.positions[car.current_vertex]
        if action is None or action.kind != "drive":
            return start
        edge = self.grid.nav.graph.edge(action.edge)
        end = self.positions[edge.other(car.current_vertex)]
        portion = min(1.0, max(0.0, (self.view_time - action.start) /
                               max(action.due - action.start, 1e-9)))
        return (int(start[0] + (end[0] - start[0]) * portion),
                int(start[1] + (end[1] - start[1]) * portion))

    def draw(self, surface):
        surface.fill((15, 21, 32))
        graph = self.grid.nav.graph
        panel_x = self.size[0] - 330
        pygame.draw.rect(surface, (23, 32, 45), (panel_x, 0, 330, self.size[1]))
        for edge in graph.edges.values():
            color = ((226, 92, 99) if edge.is_blocked else (154, 119, 226) if edge.is_shortcut
                     else (234, 177, 80) if edge.status == "Restricted" else (85, 104, 125))
            a, b = self.positions[edge.frm], self.positions[edge.to]
            pygame.draw.line(surface, color, a, b, 5 if edge.is_shortcut else 3)
            if edge.directed:
                x, y = (a[0]+b[0])/2, (a[1]+b[1])/2
                angle = math.atan2(b[1]-a[1], b[0]-a[0])
                tip = (x+9*math.cos(angle), y+9*math.sin(angle))
                pygame.draw.circle(surface, color, tip, 4)
        for vertex in graph.vertices.values():
            color = ((76, 185, 243) if vertex.checkpoint_order else
                     (245, 206, 86) if vertex.type == "FuelStation" else
                     (62, 211, 224) if vertex.type == "NitroPickup" and vertex.active else
                     (235, 239, 243) if vertex.type == "Finish" else
                     (79, 211, 141) if vertex.type == "Start" else (120, 139, 156))
            x, y = self.positions[vertex.id]
            pygame.draw.circle(surface, color, (x, y), 9)
            if vertex.checkpoint_order:
                self.label(surface, str(vertex.checkpoint_order), x-4, y-9, 19, (11, 18, 29))
        for car in self.grid.cars:
            x, y = self.car_position(car)
            offset = (-10, -10, 10, 10)[car.id]
            pygame.draw.circle(surface, COLORS[car.id], (x+offset, y+offset), 9)
            pygame.draw.circle(surface, (10, 15, 23), (x+offset, y+offset), 9, 2)

        player = self.grid.cars[0]
        x = panel_x + 20
        self.label(surface, self.circuit_name, x, 16, 34)
        self.label(surface, f"Round {self.round_number}/{len(self.circuits)}    Time {self.view_time:.1f}s", x, 53)
        if player.returning:
            target = "Start"
        elif player.checkpoint_index == len(player.checkpoints):
            target = "Finish"
        else:
            target = f"CP {player.next_checkpoint}"
        lap = min(len(player.lap_times) + 1, self.grid.laps)
        self.label(surface, f"Lap {lap}/{self.grid.laps}    Target {target}    Speed {self.speed:g}x", x, 79)
        self.label(surface, f"Fuel {player.fuel:.1f}    Nitro {player.nitro_charges}", x, 105)
        self.label(surface, "Drivers", x, 146, 26)
        for i, car in enumerate(self.grid.cars):
            status = car.result.status if car.result else f"Lap {len(car.lap_times)+1}"
            self.label(surface, f"{NAMES[i]}  {status}", x+(i%2)*154, 177+(i//2)*25, 19, COLORS[i])

        self.label(surface, f"Championship top {self.k}", x, 248, 28)
        if self.round_results or not self.grid.has_progress:
            pts_label = "Confirmed points"
        else:
            pts_label = "Projected points"
        self.label(surface, f"{pts_label}    K changes list size", x, 277, 18, (168, 186, 207))
        for place, entry in enumerate(self.leaders, 1):
            y = 305 + (place - 1) * 24
            self.label(surface, f"{place}.  {NAMES[entry.racer_id]}", x, y, 22, COLORS[entry.racer_id])
            self.label(surface, f"{entry.total_points} pts", x+205, y, 22)

        if self.round_results:
            self.label(surface, "Race result", x, 425, 26)
            for i, row in enumerate(self.round_results):
                finish = "DNF" if row.finish_time is None else f"{row.finish_time:.2f}s"
                self.label(surface, f"{row.finish_position}. {NAMES[row.racer_id]}   {finish}   +{row.points_awarded}",
                           x, 458+i*24, 21, COLORS[row.racer_id])
        else:
            self.label(surface, "Choose road", x, 425, 26)
            options = self.choices()
            if options:
                selected = self.selected % len(options)
                start = max(0, selected - 5)
                for i, edge in enumerate(options[start:start+6], start):
                    dest = edge.other(player.current_vertex)
                    marker = ">" if i == selected else " "
                    self.label(surface, f"{marker} Road {edge.id} to {dest}  fuel {edge.effective_fuel:.1f}",
                               x, 458+(i-start)*23, 20)
        for i, line in enumerate(self.feed):
            self.label(surface, line[:36], x, 612+i*23, 19, (168, 186, 207))
        self.label(surface, self.message, 18, self.size[1]-49, 21, (246, 205, 115))
        controls = "Arrows choose  Enter drive  R refuel  Space nitro  W wait  Tab speed  Esc exit"
        if self.round_results:
            controls = "K standings   Esc exit"
        self.label(surface, controls, 18, self.size[1]-25, 19)

    def run(self, surface=None):
        pygame.init()
        surface = surface or pygame.display.set_mode(self.size)
        pygame.display.set_caption("Smart Racing Championship")
        clock = pygame.time.Clock()
        while True:
            for event in pygame.event.get():
                if self.handle_event(event) == "back":
                    return self.grid
            self.update(clock.tick(60) / 1000)
            self.draw(surface)
            pygame.display.flip()


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("circuit", nargs="?", type=Path, help="play a single circuit")
    mode.add_argument("--championship", action="store_true", help="play all three circuits in order")
    parser.add_argument("--laps", type=int, default=2, help="laps per circuit (default: 2)")
    args = parser.parse_args()
    if args.laps < 1:
        parser.error("--laps must be positive")
    paths = CHAMPIONSHIP_CIRCUITS if args.championship else [args.circuit or CHAMPIONSHIP_CIRCUITS[0]]
    first, *following = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    RacingScreen(first, laps=args.laps, following_circuits=following).run()


if __name__ == "__main__":
    main()
