"""Deterministic circuit events and the independent effects they leave on the graph."""
from dataclasses import dataclass, field
from math import isfinite

from common.heap import MinHeap
from graph import FUEL_STATION, NITRO_PICKUP, Navigator
from race.clock import timestamp


@dataclass(frozen=True)
class EventRule:
    priority: int
    value: bool | int | float
    duration: float | None = None


RULES = {
    "road_blockage": EventRule(1, True),
    "shortcut": EventRule(2, False),          # True opens the shortcut
    "oil_spill": EventRule(3, 2, 20),
    "speed_restriction": EventRule(4, 1.5, 15),
    "fuel_station": EventRule(5, False, 30),  # False suspends service
    "nitro_booster": EventRule(6, True, 25),
}
SERVICES = {"fuel_station": FUEL_STATION, "nitro_booster": NITRO_PICKUP}


@dataclass(frozen=True)
class Event:
    id: int                    # also the unique insertion sequence
    at: float
    kind: str
    target: int
    value: bool | int | float
    duration: float | None
    expires: int | None = None  # ID of the effect this expiry removes

    @property
    def priority(self):
        return RULES[self.kind].priority


@dataclass
class RoadEffects:
    blocked: bool
    shortcut_open: bool
    time_factor: float
    extra_difficulty: int
    obstacle_penalty: float
    active: dict[int, Event] = field(default_factory=dict)

    @classmethod
    def from_edge(cls, edge):
        # An initially blocked shortcut starts with its gate closed.
        return cls(edge.is_blocked and not edge.is_shortcut,
                   not (edge.is_shortcut and edge.is_blocked),
                   edge.time_factor, edge.extra_difficulty, edge.obstacle_penalty)

    def apply(self, nav, event):
        if event.expires is not None:
            self.active.pop(event.expires, None)
        elif event.duration is not None:
            self.active[event.id] = event
        elif event.kind == "road_blockage":
            self.blocked = event.value
        else:
            self.shortcut_open = event.value
            # A permanent gate command supersedes all earlier gate commands.
            self.active = {k: v for k, v in self.active.items() if v.kind != "shortcut"}

        blocked, gate_open = self.blocked, self.shortcut_open
        factor, difficulty, penalty = self.time_factor, self.extra_difficulty, self.obstacle_penalty
        for effect in self.active.values():  # chronological activation order
            if effect.kind == "road_blockage":
                blocked = True
            elif effect.kind == "shortcut":
                gate_open = effect.value
            elif effect.kind == "oil_spill":
                difficulty = max(difficulty, effect.value)
                penalty = max(penalty, effect.value / 4)
                factor = max(factor, 1.0 + 0.1 * effect.value)
            elif effect.kind == "speed_restriction":
                factor = max(factor, effect.value)

        edge = nav.graph.edge(event.target)
        if (factor, difficulty, penalty) != (edge.time_factor, edge.extra_difficulty, edge.obstacle_penalty):
            nav.setEdgeEffects(edge.id, time_factor=factor, extra_difficulty=difficulty,
                               obstacle_penalty=penalty)
        should_block = blocked or not gate_open
        if should_block != edge.is_blocked:
            if should_block:
                nav.blockEdge(edge.id)
            else:
                nav.unblockEdge(edge.id)


class EventQueue:
    def __init__(self, navigator: Navigator):
        self.nav = navigator
        self.heap = MinHeap()
        self.now = 0.0
        self._sequence = 0
        self._pending = {}
        self._last_batch = None
        self._roads = {}
        self._service_base = {}
        self._service_effects = {}

    def schedule(self, at, kind, target, *, value=None, duration=None):
        """Return an event ID. Omitted values and durations use the circuit rules."""
        at = timestamp(at)
        if at < self.now or at == self._last_batch:
            raise ValueError("Cannot schedule into the past or a completed batch")
        if kind not in RULES:
            raise ValueError(f"Unknown event kind {kind!r}")
        if type(target) is not int:
            raise ValueError("Event target must be an integer ID")
        rule = RULES[kind]
        value = rule.value if value is None else value
        duration = rule.duration if duration is None else duration
        if duration is not None:
            duration = timestamp(duration)
            if timestamp(at + duration) <= at:
                raise ValueError("Expiry must occur after activation")
        self._validate(kind, target, value, duration)
        return self._push(at, kind, target, value, duration)

    def _validate(self, kind, target, value, duration):
        graph = self.nav.graph
        if kind in SERVICES:
            if not graph.has_vertex(target) or graph.vertex(target).type != SERVICES[kind]:
                raise ValueError(f"{kind} requires a {SERVICES[kind]} target")
        else:
            if target not in graph.edges:
                raise ValueError(f"Unknown road {target}")
            if kind == "shortcut" and not graph.edge(target).is_shortcut:
                raise ValueError("Gate commands require a shortcut")

        if kind == "oil_spill":
            if type(value) is not int or not 1 <= value <= 4:
                raise ValueError("Oil severity must be an integer from 1 to 4")
        elif kind == "speed_restriction":
            if type(value) not in (int, float) or not isfinite(value) or value <= 1:
                raise ValueError("Restriction time factor must exceed 1")
        elif type(value) is not bool:
            raise ValueError(f"{kind} requires a boolean value")
        elif kind == "road_blockage" and not value and duration is not None:
            raise ValueError("Clear a persistent blockage without a duration")
        elif kind == "nitro_booster" and not value:
            raise ValueError("A nitro booster activates a pickup")

    def _push(self, at, kind, target, value, duration, expires=None):
        self._sequence += 1
        event = Event(self._sequence, at, kind, target, value, duration, expires)
        self._pending[event.id] = event
        self.heap.push((at, event.priority, event.id, event))
        return event.id

    def cancel(self, event_id):
        """Cancel a pending activation. Its heap slot is reclaimed at the top."""
        event = self._pending.get(event_id)
        if event is None or event.expires is not None:
            return False
        del self._pending[event_id]
        return True

    @property
    def next_time(self):
        while self.heap and self.heap.peek()[2] not in self._pending:
            self.heap.pop()
        return self.heap.peek()[0] if self.heap else None

    def collect_pickup(self, target):
        vertex = self.nav.graph.vertex(target)
        if vertex.type != NITRO_PICKUP or not vertex.active:
            return False
        # One physical pickup per vertex. Old expiries cannot respawn it.
        self._service_base[target] = False
        self._service_effects.pop(target, None)
        self.nav.setVertexActive(target, False)
        return True

    def _apply(self, event):
        target = event.target
        if event.kind in SERVICES:
            vertex = self.nav.graph.vertex(target)
            base = self._service_base.setdefault(target, vertex.active)
            active = self._service_effects.setdefault(target, {})
            if event.expires is None:
                active[event.id] = event.value
            else:
                active.pop(event.expires, None)
            available = next(reversed(active.values())) if active else base
            if available != vertex.active:
                self.nav.setVertexActive(target, available)
        else:
            if target not in self._roads:
                self._roads[target] = RoadEffects.from_edge(self.nav.graph.edge(target))
            self._roads[target].apply(self.nav, event)
        if event.duration is not None:
            self._push(timestamp(event.at + event.duration), event.kind, target,
                       event.value, None, expires=event.id)

    def batches_until(self, until):
        """Advance the live track, yielding one complete same-time batch per Lab step."""
        until = timestamp(until)
        if until < self.now:
            raise ValueError("Event clock cannot go backwards")
        at = self.next_time
        while at is not None and at <= until:
            self.now = self._last_batch = at
            batch = []
            while self.next_time == at:
                event = self.heap.pop()[3]
                del self._pending[event.id]
                self._apply(event)
                batch.append(event)
            yield tuple(batch)
            at = self.next_time
        self.now = until
