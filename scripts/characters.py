"""Compile, inspect and run portable character sheets. See CHARACTERS.md."""

import argparse
import hashlib
import json
from pathlib import Path
from collections import Counter

if __package__:
    from . import abilities as engine, sheets, rule_sources, codex_bindings
else:
    import abilities as engine
    import sheets, rule_sources, codex_bindings


def open_references(references):
    if references is None or isinstance(references, rule_sources.Catalog):
        return references
    rows = rule_sources.registry() if references == "registry" else rule_sources.exported(references)
    return rule_sources.Catalog(rows)


def compile_files(paths, overlay=None, layout=None, catalogs=(), references=None, bind_codex=False):
    pairs = [sheets.read(p) for p in paths]
    patch, stamp = sheets.read(overlay) if overlay else ({}, None)
    sources = [x for x, _ in pairs]
    stamps = []
    for path in catalogs:
        data, meta = sheets.read(path)
        if set(data) != {"library"} or not isinstance(data["library"], dict):
            raise ValueError("catalog requires a library object")
        library = patch.setdefault("library", {})
        for name, rule in data["library"].items():
            if (
                name in library
                or name in engine.BUILTINS
                or any(name in x.get("library", {}) for x in sources)
            ):
                raise ValueError("duplicate catalog entry " + name)
            library[name] = rule
        stamps.append(meta)
    if layout:
        mapping, meta = sheets.read(layout)
        sources = [sheets.edition_import.map_export(sources[0], mapping)] + sources[1:]
    catalog = open_references(references)
    if bind_codex:
        if catalog is None:
            raise ValueError("--bind-codex requires --references")
        intake = sheets.compile_sheet(sources, patch)
        patch, bindings = codex_bindings.bind(intake["card"], patch, catalog)
    result = engine.validate(sheets.compile_sheet(sources, patch, catalog=catalog))
    if bind_codex:
        result["codex_bindings"] = bindings
    if layout:
        result["layout"] = mapping
        result["layout_input"] = meta
        result["original_export"] = pairs[0][0]
    result["inputs"] = [meta for _, meta in pairs]
    result["catalog_inputs"] = stamps
    result["overlay"] = patch
    result["overlay_input"] = stamp
    return result


def load(path):
    obj = sheets.decode(Path(path).read_text(encoding="utf-8-sig"))
    if "sources" in obj:
        if obj.get("version") != 1:
            raise ValueError("unsupported compiled version")
        fresh = engine.validate(sheets.compile_sheet(obj["sources"], obj.get("overlay")))
        for key in (
            "card",
            "rules",
            "ready",
            "errors",
            "transcriptions",
            "spell_sources",
            "castings",
            "fields",
            "qualification",
            "feat_checks",
            "fighter_checks",
            "monk_progression",
        ):
            if fresh.get(key) != obj.get(key):
                raise ValueError("stale or edited compiled file, recompile " + str(path))
        return fresh
    return engine.validate(sheets.compile_sheet(obj))


def render(r):
    c = r["card"]
    lines = [
        "# " + str(c.get("name", "Unnamed")),
        "",
        "**" + ("Ready for declared scope" if r["ready"] else "Review required") + "**",
        "",
        str(c.get("scope", "Declared sheet only")),
        "",
    ]
    lines += ["## Play card", "", "| Field | Value |", "|---|---|"]
    for key in (
        "system",
        "status",
        "level",
        "classes",
        "cp",
        "hp",
        "max_hp",
        "ac",
        "touch",
        "dr",
        "sr",
        "initiative",
        "bab",
        "saves",
        "initial_form",
        "defense",
        "dodge",
        "repeat",
        "reactions",
        "prepared_limit",
    ):
        if key in c:
            lines.append("|" + key + "|" + str(c[key]) + "|")
    if c.get("forms"):
        lines += [
            "",
            "## Equipment and form changes",
            "",
            "Defense in the play card is the underlying rating. Use the current row below during play.",
            "",
            "|Form|Parry|Dodge|On loss|Automatic next choice|",
            "|---|---|---|---|---|",
        ]
        for name, form in c["forms"].items():
            lines.append(
                "|"
                + "|".join(
                    map(
                        str,
                        [
                            name,
                            str(form.get("defense", c.get("defense")))
                            + ("U" if form.get("unbalanced") else ""),
                            form.get("dodge", c.get("dodge")),
                            form.get("lost", {}),
                            form.get("auto", "—"),
                        ],
                    )
                )
                + "|"
            )
    lines += [
        "",
        "## Ability coverage",
        "",
        "| Ability | Window | Cost | Limit |",
        "|---|---|---|---|",
    ]
    for key in c.get("policy", []):
        if key not in r["rules"]:
            continue
        rule = r["rules"][key]
        limits = []
        if rule.get("forms"):
            limits.append(" / ".join(rule["forms"]))
        if rule.get("manual"):
            limits.append("manual")
        if rule.get("requires_effect"):
            limits.append("requires " + rule["requires_effect"])
        if "max_current_hp" in rule:
            limits.append("HP ≤ " + str(rule["max_current_hp"]))
        if rule["time"] == "initial":
            limits.extend(
                e["stat"]
                + " "
                + format(e["value"], "+d")
                + " ("
                + (
                    "encounter"
                    if e["until"] == "encounter"
                    else str(e.get("turns", 1)) + " own turns"
                )
                + ")"
                for e in rule["effects"]
            )
        if rule.get("prepared"):
            limits.append("prepared")
        if rule.get("cooldown"):
            limits.append(str(rule["cooldown"]) + " turns")
        if rule.get("when"):
            limits.append(rule["when"])
        lines.append(
            "|"
            + key
            + "|"
            + rule["time"]
            + "|"
            + str(rule.get("cost") or "—")
            + "|"
            + (", ".join(limits) or "—")
            + "|"
        )
    lines += [
        "",
        "## Translation worksheet",
        "",
        "Explicit values take precedence. Brackets give inclusive source ranges. An open upper bound is shown as null.",
        "",
        "| d20 | Native | Basis |",
        "|---|---|---|",
    ]
    attrs = {**c.get("attributes", {}), **c.get("native_attributes", {})}
    for k, v in sheets.ABILITY.items():
        left = attrs.get(k, r["inverse_ranges"].get(k))
        right = attrs.get(v, r["suggestions"].get(v))
        if left is None and right is None:
            continue
        basis = "both supplied" if k in attrs and v in attrs else "conversion candidate"
        lines.append(f"|{k.upper()} {left}|{v.upper()} {right}|{basis}|")
    for k, v in r["suggestions"].get("native_skills", {}).items():
        lines.append(f"|{k} {c['skills'][k]:+}|{v}|total bonus band|")
    for k, v in (
        r["inverse_ranges"]
        .get("native_skill_totals", r["inverse_ranges"].get("d20_skill_totals", {}))
        .items()
    ):
        total = c.get("native_skills", c.get("skills", {}))[k]
        lines.append(f"|{v}|{k} {total}|inverse band only|")
    lines += [""]
    for title, data in [
        ("Blocking items", r["errors"]),
        ("Excluded from this scope", c.get("omitted", [])),
        ("Notes", r["notes"]),
        ("Inputs", r.get("inputs", r.get("sources", []))),
        ("Overrides and conflicts", r["changes"]),
    ]:
        if data:
            lines += ["## " + title, ""] + ["- " + str(x) for x in data] + [""]
    for title, data in [
        ("Resolved fields", {k: v for k, v in c.items() if k not in ("abilities", "unparsed")}),
        ("Derived values", r["derived"]),
        ("Translation candidates", r["suggestions"]),
        ("Inverse ranges, inclusive", r["inverse_ranges"]),
        ("Executable abilities", r["rules"]),
        ("Unparsed material", c.get("unparsed", [])),
    ]:
        if data:
            lines += [
                "## " + title,
                "",
                "```json",
                json.dumps(data, indent=2, ensure_ascii=False),
                "```",
                "",
            ]
    if r.get("spell_sources"):
        lines.extend(["", "## Scoped spell effects", ""])
        for spell in r["spell_sources"]:
            duration = f"{spell['rounds']} rounds" if spell["rounds"] else "instantaneous"
            lines.append(f"- {spell['name']} — caster level {spell['level']}, {duration}. Resolve in the roster.")
    if r.get("qualification"):
        lines.extend(["", "## Training history", ""])
        for step in r["qualification"]["checks"]:
            lines.append(
                f"- Warblade {step['level']}, initiator {step['initiator']} — {step['learn']} ({len(step['support'])} supporting choices, {step['required']} required)"
            )
    if r.get("fighter_checks"):
        lines.extend(
            [
                "",
                "## Fighter bonus selection history",
                "",
                "| Level | Selection | Qualification |",
                "|---:|---|---|",
            ]
        )
        for check in r["fighter_checks"]:
            lines.append(f"| {check['level']} | {check['name']} | {check['status']} |")
    if r.get("feat_checks"):
        lines.extend(["", "## Current feat prerequisites", ""])
        for check in r["feat_checks"]:
            lines.append(f"- {check['name']} — {check['status']}")
    if r.get("codex_bindings"):
        lines.extend(["", "## Codex feature bindings", ""])
        for binding in r["codex_bindings"]:
            lines.append(f"- {binding['label']} — {binding['status']}")
    if r.get("transcriptions"):
        lines.extend(
            [
                "",
                "## Executable transcriptions",
                "",
                "The sheet supplies the grant. See the training and prerequisite checks where available.",
                "",
            ]
        )
        for t in r["transcriptions"]:
            lines.append(f"- {t['name']} ({t['book']} {t['page'] or ''}) — {t['basis']}")
            if t["prerequisite"]:
                lines.append("  - " + t["prerequisite"])
    if "source_evidence" in r:
        lines.extend(
            [
                "",
                "## Edition references",
                "",
                "Matches document provenance only. Check executable coverage separately.",
                "",
            ]
        )
        for e in r["source_evidence"]:
            lines.append(f"- {e['name']} ({e['system']}) — {e['status']}")
            for hit in e["matches"]:
                lines.append(
                    f"  - {hit['family']} · {hit['book'] or hit['source']} {hit['page'] or ''}".rstrip()
                )
    return "\n".join(lines)


def check_pair(reports, scoped):
    for i, r in enumerate(reports):
        if not r["ready"]:
            raise ValueError(str(r["errors"]))
        if r["coverage"] == "scoped" and not scoped:
            raise ValueError("partial sheet, specify --scoped to run only declared coverage")

        def inspect(e):
            target = reports[1 - i if e.get("target") == "other" or e["op"] == "profile" else i][
                "card"
            ]
            if "declare" in e and e["declare"]["save"] not in target.get("saves", {}):
                raise ValueError("missing declaration save " + e["declare"]["save"])
            if "save" in e and e["save"] not in target.get("saves", {}):
                raise ValueError("missing save " + e["save"])
            if e.get("touch") and "touch" not in target:
                raise ValueError("missing touch AC")
            if e.get("sr") and "sr" not in target:
                raise ValueError("declare SR, including zero")
            for sub in e.get("on_hit", []) + e.get("effects", []):
                inspect(sub)

        for a in r["rules"].values():
            for e in a["effects"]:
                inspect(e)


def dump(obj, path):
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    if path:
        Path(path).write_text(text, encoding="utf8")
    else:
        print(text)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compile")
    c.add_argument("sheets", nargs="+")
    c.add_argument("--references", help="registry or local Codex JSON/HTML")
    c.add_argument("--bind-codex", action="store_true", help="reuse executable Codex feature mappings")
    c.add_argument("--overlay")
    c.add_argument("--layout")
    c.add_argument("--catalog", action="append", default=[])
    c.add_argument("-o", required=True)
    sub.add_parser("catalog")
    native = sub.add_parser("native-check")
    native.add_argument("sheet")
    native.add_argument("skill")
    native.add_argument("--modifier", type=int, default=0)
    native.add_argument("--seed", type=int, default=0)
    native.add_argument("--count", type=int, default=1)
    r = sub.add_parser("run")
    r.add_argument("pair", nargs=2)
    r.add_argument("--scoped", action="store_true")
    r.add_argument("--count", type=int, default=1)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--goal", type=int, default=0)
    r.add_argument("--rounds", type=int, default=60)
    r.add_argument("-o")
    t = sub.add_parser("step")
    t.add_argument("checkpoint")
    t.add_argument("--plan", default="{}")
    t.add_argument("-o")
    q = sub.add_parser("start")
    q.add_argument("pair", nargs=2)
    q.add_argument("--seed", type=int, default=0)
    q.add_argument("--scoped", action="store_true")
    q.add_argument("-o")
    args = p.parse_args()
    if args.cmd == "catalog":
        dump(engine.BUILTINS, None)
        return
    if args.cmd == "native-check":
        raw, _ = sheets.read(args.sheet)
        c = raw.get("card", raw)
        native_skills = c.get(
            "native_skills",
            (
                c.get("skills", {})
                if sheets.edition_import.normalize(c).get("system") == "gurps4"
                else {}
            ),
        )
        value = sheets.integer(native_skills[args.skill])
        if args.count < 1:
            raise ValueError("positive count required")
        with engine.skill_check.seeded(args.seed):
            outcomes = Counter()
            for _ in range(args.count):
                event = engine.skill_check.check_gurps(args.skill, value, args.modifier)
                outcomes["success" if event["success"] else "failure"] += 1
        dump(
            (
                event
                if args.count == 1
                else dict(skill=args.skill, rating=value, seed=args.seed, counts=outcomes)
            ),
            None,
        )
        return
    if args.cmd == "compile":
        r = compile_files(args.sheets, args.overlay, args.layout, args.catalog, args.references, args.bind_codex)
        dest = Path(args.o)
        if dest.suffix.lower() != ".json":
            raise ValueError("choose a .json destination")
        if any(
            Path(x).resolve() in (dest.resolve(), dest.with_suffix(".md").resolve())
            for x in args.sheets + [args.overlay, args.layout, args.references] + args.catalog
            if x
        ):
            raise ValueError("output would overwrite source")
        dump(r, dest)
        dest.with_suffix(".md").write_text(render(r), encoding="utf8")
        print("READY " + r["coverage"] if r["ready"] else "REVIEW " + str(r["errors"]))
        return 0 if r["ready"] else 2
    if args.cmd == "step":
        state = sheets.decode(Path(args.checkpoint).read_text(encoding="utf8"))
        new, event = engine.step(state, sheets.decode(args.plan))
        new["last_event"] = event
        dump(new, args.o)
        return
    reports = [load(x) for x in args.pair]
    check_pair(reports, args.scoped)
    if args.cmd == "start":
        dump(engine.start(reports, args.seed), args.o)
        return
    if min(args.rounds, args.count) < 1 or args.goal < 0:
        raise ValueError("invalid limits")
    counts = Counter()
    transitions = Counter()
    uses = Counter()
    openings = Counter()
    changed_wins = Counter()
    log = []
    for seed in range(args.seed, args.seed + args.count):
        state = engine.start(reports, seed)
        changed = set()
        for _ in range(args.rounds * 2):
            event = engine.Turn(state, args.goal).run({})
            for e in event["events"]:
                if "opening" in e:
                    key = str(e["actor"]) + " " + e["opening"]
                    openings[key + " observed"] += 1
                    for flag in ("recognized", "slot_spent", "changed"):
                        if e.get(flag):
                            openings[key + " " + flag] += 1
                    if "replacement" in e:
                        openings[key + " rerolled"] += 1
                    if e.get("changed"):
                        changed.add(key)
                if "transition" in e:
                    transitions[
                        str(e["actor"]) + " " + e["previous"] + " -> " + e["transition"]
                    ] += 1
                if "ability" in e:
                    uses[str(e["actor"]) + " " + e["ability"]] += 1
            if args.count == 1:
                log.append(event)
            if state["winner"] is not None:
                break
        for key in changed:
            changed_wins[key + " winner " + str(state["winner"])] += 1
        counts["draw" if state["winner"] is None else str(state["winner"])] += 1
    result = dict(
        names=[r["card"]["name"] for r in reports],
        scope=[r["card"].get("scope") for r in reports],
        excluded=[r["card"].get("omitted", []) for r in reports],
        fingerprints=[
            hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest() for r in reports
        ],
        first_seed=args.seed,
        count=args.count,
        goal=args.goal,
        round_limit=args.rounds,
        results=counts,
        uses=uses,
    )
    if transitions:
        result["transitions"] = transitions
    if openings:
        result.update(openings=openings, outcomes_after_change=changed_wins)
    if log:
        result.update(events=log, final=state)
    dump(result, args.o)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        raise SystemExit("Input error: " + str(exc))
