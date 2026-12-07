"""Compare complete private rehearsal histories with both schedulers."""

import sys
from pathlib import Path

if __package__:
    from .divergence import compare
else:
    from divergence import compare

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/roster"))
import rehearsal

if __name__ == "__main__":
    fixture = Path(sys.argv[1])
    expected = rehearsal.run(fixture)
    with rehearsal.roster.clock.native(Path(sys.argv[2]).resolve(), "replay"):
        actual = rehearsal.run(fixture)
    compare(
        dict(turns=expected["turns"], endpoint=expected),
        dict(turns=actual["turns"], endpoint=actual),
        dict(fixture=str(fixture.resolve())),
        sys.argv[2],
    )
    print("Matched", actual["dice"], "faces", actual["hp"])
