"""Compare complete private rehearsal histories with both schedulers."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/roster"))
import rehearsal

if __name__ == "__main__":
    fixture = Path(sys.argv[1])
    expected = rehearsal.run(fixture)
    with rehearsal.roster.clock.native(Path(sys.argv[2]).resolve(), "replay"):
        actual = rehearsal.run(fixture)
    if actual != expected:
        raise SystemExit("Rehearsal histories differ")
    print("Matched", actual["dice"], "faces", actual["hp"])
