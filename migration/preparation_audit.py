"""Inventory rules across pit configurations and count decision evidence by configuration.

Reference run: the fights run on the Python roster resolver
(``pit.fight(kernel=False)``), the rollback reference, not on the default
kernel turn. The kernel's parity with it is checked by
``migration/compare_pits.py`` and ``migration/release_check.py``.
"""

from collections import Counter, defaultdict
from itertools import combinations
import json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def run():
    rows = defaultdict(Counter)
    variants = defaultdict(set)
    total = 0
    for mode in ("measured", "open", "bound"):
        for stance in ("P", "D"):
            for keys in combinations(pit.MANEUVERS, 4):
                school = stance + "-" + "".join(keys)
                cards = pit.prepare(mode, school)
                with tempfile.TemporaryDirectory() as folder:
                    loaded = []
                    for i, report in enumerate(cards):
                        path = Path(folder) / f"{i}.json"
                        path.write_text(json.dumps(report), encoding="utf8")
                        restored = pit.r.cli.load(path)
                        for field in (
                            "card",
                            "rules",
                            "derived",
                            "feat_checks",
                            "fields",
                            "transcriptions",
                        ):
                            if restored.get(field) != report.get(field):
                                raise ValueError((mode, school, i, field))
                        loaded.append(restored)
                    cards = loaded
                _, logs = pit.fight(
                    cards, mode, school, 5, 91000 + total, adaptive=True, revision=2, trace=True, kernel=False
                )
                total += 1
                seen = defaultdict(set)
                for turn in logs:
                    for event in turn["events"]:
                        i = event.get("actor")
                        if "decision" in event:
                            for field in ("legal", "rejected"):
                                for name in event[field]:
                                    seen[i, name].add(field)
                        if "ability" in event and event["ability"] in cards[i]["rules"]:
                            seen[i, event["ability"]].add("used")
                for i, card in enumerate(cards):
                    for name, rule in card["rules"].items():
                        key = (card["card"]["name"], name, rule["time"])
                        variants[key].add(json.dumps(rule, sort_keys=True))
                        rows[key]["present"] += 1
                        rows[key].update(seen[i, name])
    print("# Phase 4 preparation coverage\n")
    print(
        f"{total} configurations and {total*2} compiled sheet reloads. Each uses one distinct seed starting at 91000, five feet apart, adaptive revision 2. Each mode combines two starting stances with all 35 four-maneuver preparations. Counts are configurations with at least one observation. Variants count distinct compiled rule bodies. These trials check reachability. They cannot certify effect correctness or estimate win rates for individual preparations. Initial passives are installed separately. Manual choices need controlled tests.\n"
    )
    for actor in sorted({k[0] for k in rows}):
        keys = sorted(k for k in rows if k[0] == actor)
        used = sum(bool(rows[k]["used"]) for k in keys)
        both = sum(bool(rows[k]["used"] and rows[k]["rejected"]) for k in keys)
        print(
            f"## {actor}\n\n{used} of {len(keys)} named rules executed. {both} had both execution and rejection evidence.\n"
        )
        print(
            "| Rule | Window | Variants | Present | Legal | Rejected | Used |\n|---|---|---:|---:|---:|---:|---:|"
        )
        for k in keys:
            print(
                "| "
                + " | ".join(
                    map(
                        str,
                        [k[1], k[2], len(variants[k])]
                        + [rows[k][f] for f in ("present", "legal", "rejected", "used")],
                    )
                )
                + " |"
            )
        print()


if __name__ == "__main__":
    run()
