"""Run the dated exhibition suite from a new output directory, retaining every input."""

import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import surface

ROOT = Path(__file__).resolve().parents[2]


def run(source, output, modes, count, seed, python=False):
    source = source.resolve()
    output = output.resolve()
    if count < 1 or len(set(modes)) != len(modes):
        raise ValueError("positive count and distinct modes required")
    config = json.loads((source / "party.json").read_text(encoding="utf8"))
    names = ["party.json", *config.get("catalogs", [])]
    for entry in config["characters"]:
        names.extend(entry["sources"])
        names.extend(entry[key] for key in ("overlay", "layout") if key in entry)
    output.mkdir(parents=True, exist_ok=False)
    for name in set(names):
        path = (source / name).resolve()
        if not path.is_relative_to(source) or Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("keep example inputs inside source directory")
        (output / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, output / name)
    with (output / "summary.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["mode", "seed", "count", "Arik", "Rilvyr", "draw", "disarms", "Arik wins after disarm",
             # Counted in "draw" by the roster; the duel resolver gave them
             # to Rilvyr. Pending the owner (characters.MUTUAL_KNOCKOUT).
             "mutual knockouts (pending ruling)"]
        )
        for mode in modes:
            surface.write(output, mode)
            with (output / (mode + "-import.json")).open("w", encoding="utf8") as report:
                subprocess.run(
                    [
                        sys.executable,
                        ROOT / "scripts/prepare_party.py",
                        output / ("surface-" + mode + ".json"),
                        output / mode,
                    ],
                    check=True,
                    stdout=report,
                )
            path = output / (mode + "-results.json")
            subprocess.run(
                [
                    sys.executable,
                    ROOT / "scripts/characters.py",
                    "run",
                    output / mode / "arik.json",
                    output / mode / "rilvyr.json",
                    "--scoped",
                    "--seed",
                    str(seed),
                    "--count",
                    str(count),
                    "-o",
                    path,
                    # characters.py runs on the kernel turn; --python is its rollback.
                    *(["--python"] if python else []),
                ],
                check=True,
            )
            data = json.loads(path.read_text(encoding="utf8"))
            if data["names"] != ["Arik", "Rilvyr"]:
                raise ValueError("unexpected example roster")
            writer.writerow(
                [
                    mode,
                    seed,
                    count,
                    *[data["results"].get(k, 0) for k in ("0", "1", "draw")],
                    data.get("openings", {}).get("1 disarmed changed", 0),
                    data.get("outcomes_after_change", {}).get("1 disarmed winner 0", 0),
                    data.get("mutual_knockouts", 0),
                ]
            )
            stream.flush()
            print(mode, data["results"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", type=Path, default=Path(__file__).parent)
    parser.add_argument("--modes", nargs="+", choices=surface.MODES, default=surface.MODES)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--python", action="store_true",
                        help="rollback: run the Python roster resolver instead of the kernel turn")
    args = parser.parse_args()
    run(args.source, args.output, args.modes, args.count, args.seed, args.python)
