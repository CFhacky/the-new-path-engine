"""Generate a reproducible Phase 4 inventory from the actual compiled pit sheets.

Reference run: the fights run on the Python roster resolver
(``pit.fight(kernel=False)``), the rollback reference, not on the default
kernel turn. The kernel's parity with it is checked by
``migration/compare_pits.py`` and ``migration/release_check.py``.
"""

from pathlib import Path
from collections import Counter
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples/characters"))
import pit
import characters as cli


def walk(x):
    if isinstance(x, dict):
        yield x
        for value in x.values():
            yield from walk(value)
    elif isinstance(x, list):
        for value in x:
            yield from walk(value)


def missing_categories(report):
    """Locate every unclassified melee node, including conditional replies."""
    def visit(node, path):
        if isinstance(node, list):
            for i, child in enumerate(node):
                yield from visit(child, f"{path}[{i}]")
        elif isinstance(node, dict):
            if node.get("op") == "profile" and not node.get("ranged") and not node.get("power_category"):
                yield path
            for key, child in node.items():
                yield from visit(child, f"{path}.{key}" if path else key)

    return [(name, path) for name, rule in sorted(report["rules"].items())
            for path in visit(rule, "")]


def inventory(report):
    c = report["card"]
    rules = report["rules"]
    rows = []
    for name, r in sorted(rules.items()):
        nodes = list(walk(r))
        costs = sorted({key for node in nodes for key in node.get("cost", {})})
        categories = [
            n.get("power_category", "unclassified")
            for n in nodes
            if n.get("op") == "profile" and not n.get("ranged")
        ]
        rows.append(
            dict(
                name=name,
                window=r["time"],
                manual=bool(r.get("manual")),
                costs=costs,
                melee=categories,
                provokes=r.get("provokes", ""),
            )
        )
    return rows


def table(headers, rows):
    print("| " + " | ".join(headers) + " |")
    print("|" + "---|" * len(headers))
    for row in rows:
        print("| " + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in row) + " |")
    print()


def observations(cards):
    counts = [{name: Counter() for name in report["rules"]} for report in cards]
    for seed in range(5000, 5025):
        _, logs = pit.fight(
            cards, "measured", "default", 5, seed, adaptive=True, trace=True, revision=2, kernel=False
        )
        for turn in logs:
            for event in turn["events"]:
                if "decision" in event:
                    for name in event["legal"]:
                        counts[event["actor"]][name]["legal"] += 1
                    for name in event["rejected"]:
                        counts[event["actor"]][name]["rejected"] += 1
                if "ability" in event and event["ability"] in counts[event["actor"]]:
                    counts[event["actor"]][event["ability"]]["used"] += 1
    return counts


NOTES = {
    "Quick Draw": "A verified draw can become free. Stowing remains a move action.",
    "Improved Grapple": "Included in the supplied contest total and suppresses Grasp's grapple-start opportunity.",
    "Skill Focus (Concentration)": "Included in proposed Concentration +31.",
    "Exotic Weapon Proficiency (bastard sword)": "Grant checked against prerequisites.",
    "Weapon Focus (bastard sword)": "Included in Narrow totals.",
    "Weapon Focus (Tempest)": "Included in Tempest totals. Bond supplies proficiency.",
    "Improved Critical (Tempest)": "Included in the threat range.",
    **{
        n + " (primary)": "Included in proposed primary totals. Fighter slot checked."
        for n in (
            "Weapon Focus",
            "Weapon Specialization",
            "Greater Weapon Focus",
            "Greater Weapon Specialization",
            "Improved Critical",
        )
    },
    "Power Attack": "Direct mixed routines check each declared exchange before selection. Unknown categories require zero exchange. Nested reactions still check at execution.",
    "Combat Expertise": "Manual exchange on explicitly marked attacks. Duration is provisional.",
    "Improved Initiative": "Included in supplied totals.",
    "Iron Will": "Included in supplied totals.",
    "Blind-Fight": "Melee concealment reroll only. Other benefits need review.",
    "Point Blank Shot": "Tagged close-range profiles only.",
    "Improved Disarm": "Improved Disarm rules tested on explicit weapon fixtures. Pit weapon bindings and tactical selection remain open.",
    "Dodge": "Opening designation and reassignment tested. Separate from native Dodge.",
    "Two-Weapon Fighting": "Fixed paired profiles. Verify derivation and alternate configurations.",
    "Improved Two-Weapon Fighting": "Verify iterative off-hand slots by profile.",
    "Greater Two-Weapon Fighting": "Verify iterative off-hand slots by profile.",
    "Combat Reflexes": "Movement opportunity budget and flat-footed use are live. Other triggers remain open.",
    "Cleave": "Roster follow-up tested after a qualifying drop. Special profiles remain limited.",
    "Great Cleave": "Repeated follow-ups tested in a controlled four-actor encounter.",
    "Mobility": "Adds four dodge AC against movement opportunities and suppresses with Dexterity denial.",
    "Precise Shot": "Declared ranged profiles remove the firing-into-melee penalty. Bound to Eldritch Blast, not Lightning Arsenal (owner ruling, 7 December 2026).",
    "Improved Unarmed Strike": "Suppresses the sourced opportunity trigger on declared unarmed attacks.",
}


def run():
    print("# Phase 4 character inventory\n")
    print(
        "Generated by migration/sheet_audit.py. Measured pit, default preparation. These are scenario inputs. A passing prerequisite check does not establish acquisition or execution. The table inventories compiled rules, including nested costs and melee profiles. Unclassified means Power Attack lacks a verified damage category. See [observed decisions](DECISIONS_IN_PLAY.md) for separate execution evidence.\n"
    )
    print(
        "Decision counts use seeds 5000–5024 with adaptive revision 2. Legal and rejected count evaluations, including repeated reaction windows. Used counts execution events. Initial passives bypass selection. Zero means unobserved here. Even a nonzero count still needs an independent effect assertion. Feat notes are manual review findings.\n"
    )
    cards = pit.prepare("measured", "default")
    for report, seen in zip(cards, observations(cards)):
        c = report["card"]
        rows = inventory(report)
        print("## " + c["name"] + "\n")
        print(str(c["source"]) + "\n")
        if c["name"] == "Rilvyr":
            print("The separate opt-in weapon-disarm fixture includes the primary and reserve forms, deliberate lethal and restrained unarmed strikes, and the restrained movement opportunity. Empty-hand Dodge is 12. Rilvyr's native unarmed Parry rating remains unsourced; the 7 December 2026 Parry ruling covers Arik only. See [pit tests](../tests/test_pit.py).\n")
        if c.get("skill_ranks"):
            print("Proposed purchased ranks. These do not grant any feat.\n")
            table(["Skill", "Ranks"], sorted(c["skill_ranks"].items()))
        tumble = pit.r.sheet_tumble(c)
        print("Sheet Tumble " + ("unresolved" if tumble is None else f"{tumble:+d}") + ".\n")
        print(
            f"{len(rows)} compiled rules. BAB {c['bab']}, HP {c['max_hp']}, AC {c['ac']}, Dodge {c['dodge']}, base defense {c['defense']}. Form and encounter modifiers can change these values.\n"
        )
        if "cp_ledger" in report["derived"]:
            ledger = report["derived"]["cp_ledger"]
            print(
                f"Proposed CP total {ledger['total']}. The compiler checks this against the individual entries.\n"
            )
            table(["Account", "CP"], list(ledger["categories"].items()))
        for omission in c.get("omitted", []):
            print("- Open — " + omission)
        print("\n### Feat qualification\n")
        table(
            ["Feat", "Current prerequisites", "Source SHA prefix", "Execution review"],
            [
                (r["name"], r["status"], r["sha256"][:12], NOTES.get(r["name"], "Review needed"))
                for r in report["feat_checks"]
            ],
        )
        if report.get("fighter_checks"):
            print("### Proposed Fighter bonus selections\n")
            table(
                ["Fighter level", "Selection", "At that level"],
                [(x["level"], x["name"], x["status"]) for x in report["fighter_checks"]],
            )
        gaps = missing_categories(report)
        print("### Unclassified melee profiles\n")
        print(f"{len(gaps)} compiled locations need review. Reused profiles can share a source. "
              "A missing category matters for a nonzero Power Attack exchange. "
              "Locations are zero-based within each compiled rule.\n")
        if gaps:
            table(["Rule", "Profile path"], gaps)
        print("### Resources\n")
        pool_rows = []
        for k, v in sorted(c.get("pools", {}).items()):
            source = v.get("reset_source")
            if source:
                evidence = source["name"] + " " + source["sha256"][:12]
                status = "verified"
            elif "reset" in v:
                evidence = ""
                status = "declared; source open"
            else:
                evidence = ""
                status = "unresolved"
            pool_rows.append(
                (k, v["max"], v.get("reset", "unspecified"), evidence, status)
            )
        table(
            ["Pool", "Maximum", "Reset cadence", "Cadence evidence", "Audit state"],
            pool_rows,
        )
        if c.get("lethal_triggers"):
            print("### Automatic lethal triggers\n")
            table(
                ["Trigger", "Pool", "Radius", "Damage packets", "Result", "Scene authority", "Evidence"],
                [
                    (
                        name,
                        spec["pool"],
                        str(spec["radius"]) + " ft",
                        spec["burst"] + " shared, split " + "/".join(spec["kinds"]),
                        str(spec["stabilize"]) + " HP",
                        "save, DC, success, odd_to and explicit targets required",
                        spec["source"]["name"] + " " + spec["source"]["sha256"][:12],
                    )
                    for name, spec in sorted(c["lethal_triggers"].items())
                ],
            )
        if c.get("inventory"):
            print("### Carried inventory\n")
            carried_rows = []
            for item, record in sorted(c["inventory"].items()):
                counters = []
                for name, spec in sorted(record.get("counters", {}).items()):
                    counters.append(
                        f"{name} {spec['current']}/{spec['max']}"
                        + (" protected" if spec["protected"] else "")
                    )
                carried_rows.append(
                    (
                        item,
                        record["state"],
                        record["location"],
                        ", ".join(source["name"] + " " + source["sha256"][:12] for source in record["sources"]),
                        ", ".join(counters),
                        "non-executable; not copied into encounter pools",
                    )
                )
            table(
                ["Item", "State", "Location", "Evidence", "Protected counters", "Runtime boundary"],
                carried_rows,
            )
        if c.get("displacement_protections"):
            print("### Passive displacement protections\n")
            table(
                ["Item", "Boundary", "Explicit bypasses", "Evidence"],
                [
                    (
                        spec["item"],
                        spec["boundary"],
                        ", ".join(spec["bypass"]) or "none",
                        spec["source"]["name"] + " " + spec["source"]["sha256"][:12],
                    )
                    for spec in c["displacement_protections"]
                ],
            )
        if c.get("forms"):
            print("### Equipment and forms\n")

            def evidence(form, operation):
                source = form.get(operation + "_source")
                if source:
                    return "verified: " + source["name"] + " " + source["sha256"][:12]
                if operation == "item" and form.get("item"):
                    return "declared; source open"
                if operation in ("draw", "stow") and form.get(operation + "_action"):
                    return "declared; source open"
                return "n/a"

            table(
                [
                    "Form",
                    "Item",
                    "Ownership evidence",
                    "Draw",
                    "Draw evidence",
                    "Stow",
                    "Stow evidence",
                    "Defense override",
                    "Loss transitions",
                    "Selectable forms",
                ],
                [
                    (
                        k,
                        v.get("item", ""),
                        evidence(v, "item"),
                        v.get("draw_action", ""),
                        evidence(v, "draw"),
                        v.get("stow_action", ""),
                        evidence(v, "stow"),
                        v.get("defense", "base"),
                        v.get("lost", {}),
                        ", ".join(v.get("choices", [])),
                    )
                    for k, v in sorted(c["forms"].items())
                ],
            )
        print("### Executable rules\n")
        table(
            [
                "Rule",
                "Window",
                "Manual flag",
                "Cost pools",
                "Melee categories",
                "Provokes",
                "Legal",
                "Rejected",
                "Used",
            ],
            [
                (
                    r["name"],
                    r["window"],
                    r["manual"],
                    ", ".join(r["costs"]),
                    ", ".join(r["melee"]),
                    r["provokes"],
                    *[seen[r["name"]][k] for k in ("legal", "rejected", "used")],
                )
                for r in rows
            ],
        )
    worn = cli.compile_files(
        [ROOT / "examples/characters/arik.json"],
        overlay=ROOT / "examples/characters/arik-mask-of-varn-worn.json",
    )
    if not worn["ready"]:
        raise ValueError("Mask of Varn overlay failed: " + "; ".join(worn["errors"]))
    print("## Dated conditional attribute imports\n")
    table(
        [
            "Overlay",
            "Item state",
            "Attribute",
            "Base",
            "Effective",
            "Keyed delta",
            "Evidence",
            "Runtime boundary",
        ],
        [
            (
                "Mask of Varn worn",
                worn["card"]["inventory"]["Mask of Varn"]["state"],
                "Charisma",
                worn["card"]["attribute_adjustments"][0]["base"],
                worn["card"]["attribute_adjustments"][0]["effective"],
                "+" + str(worn["card"]["attribute_adjustments"][0]["keyed_delta"]),
                worn["card"]["attribute_adjustments"][0]["source"]["name"]
                + " "
                + worn["card"]["attribute_adjustments"][0]["source"]["sha256"][:12],
                "raw score applied; unresolved precomputed keyed totals unchanged",
            )
        ],
    )


if __name__ == "__main__":
    run()
