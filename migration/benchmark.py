"""Reproducible simulation baseline. Excludes imports, compilation and report rendering.

Reference run: the fights run on the Python roster resolver
(``pit.fight(kernel=False)``), the rollback reference, not on the default
kernel turn. The kernel's parity with it is checked by
``migration/compare_pits.py`` and ``migration/release_check.py``.
"""

import argparse, cProfile, hashlib, json, platform, pstats, statistics, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "characters"))
import pit


def run(mode, count, repeats):
    sheets = pit.prepare(mode, "default")

    def sample():
        rows = []
        for seed in range(count):
            state, log = pit.fight(sheets, mode, "default", 5, seed, kernel=False)
            rows.append(
                [
                    state["winner"],
                    len(log),
                    [u["native"]["hp"] for u in state["units"]],
                    sum(len(t["dice"]) for t in log),
                ]
            )
        return rows

    times = []
    reference = None
    for _ in range(repeats):
        start = time.perf_counter()
        rows = sample()
        times.append(time.perf_counter() - start)
        if reference is not None and rows != reference:
            raise RuntimeError("non-repeatable endpoints")
        reference = rows
    profile = cProfile.Profile()
    if profile.runcall(sample) != reference:
        raise RuntimeError("profile mismatch")
    stats = pstats.Stats(profile)
    hot = sorted(
        ((round(v[2], 6), Path(k[0]).name, k[2]) for k, v in stats.stats.items()), reverse=True
    )[:10]
    return dict(
        mode=mode,
        count=count,
        seconds=times,
        median_per_second=count / statistics.median(times),
        wins=sum(x[0] == "Arik" for x in rows),
        turns=sum(x[1] for x in rows),
        faces=sum(x[3] for x in rows),
        endpoint_digest=hashlib.sha256(
            json.dumps(rows, separators=(",", ":")).encode()
        ).hexdigest(),
        exclusive_seconds=hot,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count", type=int, default=100)
    p.add_argument("--repeats", type=int, default=3)
    a = p.parse_args()
    if min(a.count, a.repeats) < 1:
        p.error("positive sample sizes required")
    print(
        json.dumps(
            dict(
                python=platform.python_version(),
                machine=platform.machine(),
                system=platform.system(),
                cases=[run(m, a.count, a.repeats) for m in ("measured", "open", "bound")],
            ),
            indent=2,
        )
    )
