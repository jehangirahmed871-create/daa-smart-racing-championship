from graph import Edge, Graph, Navigator, Vertex
from race.engine import Race


def track(types, roads):
    """Directed test roads are (from, to, normal time, base fuel, difficulty)."""
    graph = Graph()
    for i, kind in enumerate(types):
        order = i if kind == "Checkpoint" else None
        graph.add_vertex(Vertex(i, i, 0, kind, checkpoint_order=order))
    for i, (src, dst, duration, fuel, difficulty) in enumerate(roads):
        graph.add_edge(Edge(i, src, dst, 1, duration, fuel, difficulty, directed=True))
    return Navigator(graph, default_preset="Distance")


def pit_race(**kwargs):
    return Race(track(["Start", "FuelStation", "Finish"],
                      [(0, 1, 2, 60, 1), (1, 2, 3, 70, 1)]), laps=1, **kwargs)
