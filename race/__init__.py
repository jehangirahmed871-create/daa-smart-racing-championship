"""Member 2 race simulation."""
from pathlib import Path


_DATA = Path(__file__).resolve().parents[1] / "data"
CHAMPIONSHIP_CIRCUITS = tuple(_DATA / name for name in (
    "harbor_loop.json", "ridge_pass.json", "orchard_run.json"))
