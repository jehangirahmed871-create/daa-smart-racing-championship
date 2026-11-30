import argparse
import json

from graph import Navigator, loadGraph
from race.engine import Race
from race.resources import FUEL_SCALE, MAX_NITRO, TANK


def print_step(step):
    time = step["time"]
    op = step["op"]
    if op == "events":
        entries = []
        for event in step["batch"]:
            action = f"expire #{event.expires}" if event.expires is not None else str(event.value)
            entries.append(f"#{event.id} {event.kind}[{event.target}]={action}")
        print(f"{time:8.2f} s  events  " + ", ".join(entries))
    else:
        details = " ".join(f"{k}={v}" for k, v in step.items() if k not in ("op", "time"))
        print(f"{time:8.2f} s  {op:7} {details}")


def main():
    parser = argparse.ArgumentParser(description="Run a single headless racer")
    parser.add_argument("circuit", nargs="?", default="data/sample_circuit.json")
    parser.add_argument("--laps", type=int, default=2)
    parser.add_argument("--time-limit", type=float)
    parser.add_argument("--trace", action="store_true", help="show decisions and event batches")
    parser.add_argument("--boost-at-start", action="store_true", help="spend the initial charge")
    args = parser.parse_args()
    with open(args.circuit, encoding="utf-8") as stream:
        circuit = json.load(stream)
    race = Race(Navigator(loadGraph(circuit)), args.laps, args.time_limit,
                on_step=print_step if args.trace else None)
    for event in circuit.get("events", []):
        race.events.schedule(**event)
    if args.boost_at_start:
        race.activate_nitro()
    result = race.run()
    for lap, duration in enumerate(result.lap_times, 1):
        print(f"Lap {lap}: {duration:.2f} s")
    reason = f" ({result.reason})" if result.reason else ""
    print(f"{result.status} at {result.elapsed:.2f} s, last vertex {result.vertex}{reason}")
    print(f"Fuel {race.fuel:.1f}/{TANK / FUEL_SCALE:g}, nitro charges {race.nitro_charges}/{MAX_NITRO}")


if __name__ == "__main__":
    main()
