"""Member 2 race simulation."""
from pathlib import Path

from trackgen.circuits import CIRCUIT_FILES

CHAMPIONSHIP_CIRCUITS = tuple(map(Path, CIRCUIT_FILES))
