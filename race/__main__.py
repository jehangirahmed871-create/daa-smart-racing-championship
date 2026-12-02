import argparse
import json

from graph import Navigator, loadGraph
from race.engine import Race
from race.grid import GridRace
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
    parser = argparse.ArgumentParser(description="Run a headless race")
    parser.add_argument("circuit", nargs="?")
    parser.add_argument("--laps", type=int, default=2)
    parser.add_argument("--time-limit", type=float)
    parser.add_argument("--trace", action="store_true", help="show decisions and event batches")
    parser.add_argument("--grid", action="store_true", help="run the player slot and three opponents")
    parser.add_argument("--planner", choices=("dp", "greedy"), default="dp")
    parser.add_argument("--budget", type=int, default=10, help="optional pickup detour seconds per lap")
    parser.add_argument("--boost-at-start", action="store_true", help="spend the initial charge")
    args = parser.parse_args()
    default = "data/harbor_loop.json" if args.grid else "data/sample_circuit.json"
    with open(args.circuit or default, encoding="utf-8") as stream:
        circuit = json.load(stream)
    if args.grid:
        if "racing" not in circuit or args.boost_at_start:
            parser.error("Grid mode needs a circuit with racing metadata and uses unboosted route advice")
        grid = GridRace(circuit, args.laps, args.time_limit, args.planner, args.budget,
                        print_step if args.trace else None)
        for place, car in enumerate(grid.run(), 1):
            print(f"{place}. {car.strategy:12} {car.result.status:8} {car.elapsed:.2f} s  "
                  f"laps={len(car.lap_times)} fuel={car.fuel:.1f} {car.result.reason}")
        return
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
