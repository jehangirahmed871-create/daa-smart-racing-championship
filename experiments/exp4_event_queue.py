"""Experiment 4. Measure the counted event heap and verify the live race scheduler."""
import argparse
from itertools import groupby
from operator import itemgetter
from pathlib import Path
import random
from time import perf_counter_ns

from common.heap import MinHeap
from experiments.common_exp import RESULTS, environment, timing_summary, try_pyplot, write_csv
from graph import Navigator, loadGraph
from race.events import Event, EventQueue, RULES


DEMO = Path(__file__).resolve().parents[1] / "data" / "demo_race.json"
# Specification priority, valid demo target, default expiry delay (seconds).
FIXTURES = {
    "road_blockage": (1, 0, None), "shortcut": (2, 2, None),
    "oil_spill": (3, 1, 20), "speed_restriction": (4, 3, 15),
    "fuel_station": (5, 1, 30), "nitro_booster": (6, 3, 25),
}


def workload(n, seed):
    rng = random.Random(seed)
    kinds = tuple(FIXTURES)
    events = []
    for seq in range(1, n + 1):
        at = rng.randrange(max(1, n // 4))
        kind = rng.choice(kinds)
        _, target, duration = FIXTURES[kind]
        events.append(Event(seq, at, kind, target, RULES[kind].value, duration))
    return events


def reference_order(events, cancelled):
    # An expiry gets its sequence when its activation fires. Expiries create no
    # children, so their IDs can be assigned in sorted activation order.
    activations = sorted((e.at, FIXTURES[e.kind][0], e.id, e.kind, e.target, None)
                         for e in events if e.id not in cancelled)
    expiries = []
    for at, priority, seq, kind, target, _ in activations:
        delay = FIXTURES[kind][2]
        if delay is not None:
            expiry_id = len(events) + len(expiries) + 1
            expiries.append((at + delay, priority, expiry_id, kind, target, seq))
    return sorted(activations + expiries)


def schedule_all(queue, events):
    for event in events:
        queue.schedule(event.at, event.kind, event.target)


def verify_queue(events, cancelled, deadline):
    queue = EventQueue(Navigator(loadGraph(DEMO)))
    schedule_all(queue, events)
    for seq in cancelled:
        if not queue.cancel(seq) or queue.cancel(seq):
            raise AssertionError(f"Incorrect cancellation for event {seq}")
    if len(queue.heap) != len(events) or queue.heap.pops:
        raise AssertionError("Lazy cancellation removed heap entries during marking")

    expected = reference_order(events, cancelled)
    batches = 0
    for batch, (at, records) in zip(queue.batches_until(deadline),
                                    groupby(expected, key=itemgetter(0)), strict=True):
        actual = [(e.at, e.priority, e.id, e.kind, e.target, e.expires) for e in batch]
        if actual != list(records):
            raise AssertionError(f"Live batch differs from sorted reference at {at}")
        batches += 1
    expiries = len(expected) - (len(events) - len(cancelled))
    physical = len(events) + expiries
    if queue.heap or (queue.heap.pushes, queue.heap.pops) != (physical, physical):
        raise AssertionError("Cancelled entries and expiries did not drain exactly once")
    return {
        "cancelled": len(cancelled), "activations_fired": len(events) - len(cancelled),
        "expiries_fired": expiries, "timestamp_batches": batches,
        "adjacent_time_priority_ties": sum(a[:2] == b[:2] for a, b in zip(expected, expected[1:])),
        "live_pushes": queue.heap.pushes, "live_pops": queue.heap.pops,
        "matches_sorted_reference": True,
    }


def measure_heap(entries):
    heap = MinHeap()
    start = perf_counter_ns()
    for entry in entries:
        heap.push(entry)
    insert_ms = (perf_counter_ns() - start) / 1e6
    insert_comparisons = heap.comparisons
    start = perf_counter_ns()
    for _ in range(len(entries)):
        heap.pop()
    extract_ms = (perf_counter_ns() - start) / 1e6
    return (("insert", insert_ms, heap.pushes, insert_comparisons),
            ("extract", extract_ms, heap.pops, heap.comparisons - insert_comparisons))


def measure_scheduler(events, cancelled, deadline):
    queue = EventQueue(Navigator(loadGraph(DEMO)))
    start = perf_counter_ns()
    schedule_all(queue, events)
    schedule_ms = (perf_counter_ns() - start) / 1e6
    heap = queue.heap
    insert_ops, insert_comparisons = heap.ops, heap.comparisons
    for seq in cancelled:
        queue.cancel(seq)
    start = perf_counter_ns()
    for _ in queue.batches_until(deadline):
        pass  # Consume all activations and expiries, including their graph updates.
    dispatch_ms = (perf_counter_ns() - start) / 1e6
    return (("schedule", schedule_ms, insert_ops, insert_comparisons),
            ("dispatch", dispatch_ms, heap.ops - insert_ops, heap.comparisons - insert_comparisons))


def chart(summary, directory):
    plt = try_pyplot()
    if plt is None:
        print("Install matplotlib to regenerate the chart.")
        return
    fig, (runtime, work) = plt.subplots(1, 2, figsize=(9.5, 4.3), layout="constrained")
    for phase in ("insert", "extract"):
        rows = sorted((r for r in summary if r["phase"] == phase), key=itemgetter("events"))
        counts = [r["events"] for r in rows]
        runtime.plot(counts, [r["mean_ms"] for r in rows], marker="o", label=phase)
        work.plot(counts, [r["comparisons"] / r["heap_ops"] for r in rows], marker="o", label=phase)
    for ax in (runtime, work):
        ax.set(xscale="log", xlabel="Scheduled events")
        ax.grid(alpha=0.25)
        ax.legend()
    runtime.set(title="Time to fill or drain the heap", ylabel="Mean time (ms)", yscale="log")
    work.set(title="Work per heap operation", ylabel="Mean key comparisons per operation")
    fig.savefig(directory / "exp4_heap.png", dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[128, 512, 2048, 8192, 32768])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--output-dir", type=Path, default=Path(RESULTS))
    args = parser.parse_args()
    if min(args.sizes) < 1 or args.runs < 1:
        parser.error("sizes and runs must be positive")
    print("Environment:", environment())
    raw, summary, checks = [], [], []
    for n in args.sizes:
        events = workload(n, args.seed)
        cancelled = range(10, n + 1, 10)
        deadline = max(e.at + (e.duration or 0) for e in events)
        check = verify_queue(events, cancelled, deadline)
        checks.append({"seed": args.seed, "events": n, **check})
        entries = [(e.at, e.priority, e.id, e) for e in events]
        measure_heap(entries)  # untimed warm-up
        measure_scheduler(events, cancelled, deadline)
        times = {"insert": [], "extract": [], "schedule": [], "dispatch": []}
        for run in range(1, args.runs + 1):
            phases = measure_heap(entries) + measure_scheduler(events, cancelled, deadline)
            for phase, ms, operations, comparisons in phases:
                times[phase].append(ms)
                raw.append({"seed": args.seed, "events": n, "phase": phase, "run": run,
                            "time_ms": ms, "heap_ops": operations, "comparisons": comparisons})
        for phase, _, operations, comparisons in phases:
            summary.append({"seed": args.seed, "events": n, "phase": phase, "runs": args.runs,
                            **timing_summary(times[phase]), "heap_ops": operations, "comparisons": comparisons})
        print(f"{n:6} events: sorted reference matched, {check['cancelled']} cancelled, "
              f"{check['expiries_fired']} expiries, {check['timestamp_batches']} timestamp batches")
    for filename, rows in (("exp4_raw.csv", raw), ("exp4_summary.csv", summary),
                           ("exp4_queue_checks.csv", checks)):
        print("Wrote", write_csv(filename, rows, directory=args.output_dir))
    chart(summary, args.output_dir)


if __name__ == "__main__":
    main()
