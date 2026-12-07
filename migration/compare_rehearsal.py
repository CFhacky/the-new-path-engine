"""Compare complete private rehearsal histories with both schedulers."""

import sys
from pathlib import Path

if __package__:
    from .divergence import paired
else:
    from divergence import paired

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/roster"))
import rehearsal

if __name__ == "__main__":
    fixture = Path(sys.argv[1])
    result, n = paired(
        rehearsal.roster,
        lambda: rehearsal.run(fixture),
        dict(fixture=str(fixture.resolve())),
        Path(sys.argv[2]).resolve(),
        scope="replay",
    )
    print("Matched", result["dice"], "faces", result["hp"], n, "checkpoints")
