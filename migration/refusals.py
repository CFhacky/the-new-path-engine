"""Refusal inventory of the kernel turn, generated from native/src/turn.rs.

Every ``unsupported(...)`` (and ``Stop::Unsupported(...)``) site in the kernel
turn names a reason the kernel stops with instead of resolving: the Python
reference (scripts/roster.py over abilities.py and tactics.py) is never a
silent fallback. This script lists each site with:

- its reason template and the kernel function it sits in;
- the reference status and scope, from the classification table in
  ``migration/refusals_annotations.json`` (first matching pattern wins; every
  site must match one, so a new refusal forces an inventory entry);
- whether the refusal ratchet's scene grid (tests/test_native_ratchet.py)
  reaches it, and from which scene families, from the ratchet pin
  ``migration/refusals_reached.json`` (pinned per scene, aggregated here by
  family).

Commands:
  python migration/refusals.py write            regenerate migration/REFUSALS.md
  python migration/refusals.py check            exit 1 if REFUSALS.md is stale
  python migration/refusals.py sites            every site with its line and class
  python migration/refusals.py ratchet [--write [--allow-new]] [--exe PATH]
      run the ratchet grid on the kernel and print the differences from the
      pin, per scene; with --write, rewrite the pin. The pin may only shrink:
      a scene refusal that is not pinned yet is refused unless --allow-new is
      given.
"""

import argparse
import functools
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TURN = ROOT / "native" / "src" / "turn.rs"
# Encounter creation (the start request) refuses through its own sites;
# their functions are listed as ``start::<function>``.
START = ROOT / "native" / "src" / "start.rs"
ANNOTATIONS = ROOT / "migration" / "refusals_annotations.json"
PIN = ROOT / "migration" / "refusals_reached.json"
OUT = ROOT / "migration" / "REFUSALS.md"

# A literal reason, or a format! template, as the first argument.
SITE = re.compile(r'(?:\bunsupported|Stop::Unsupported)\(\s*(?:format!\(\s*)?"((?:[^"\\]|\\.)*)"')
# The definition of unsupported() and the two places a Stop::Unsupported is
# turned into the protocol reply carry no reason of their own.
PLUMBING = re.compile(r"fn unsupported<|Err\(Stop::Unsupported\((why)?(\.into\(\))?\)\)")
FN = re.compile(r"^\s*(?:pub(?:\([a-z]+\))?\s+)?fn\s+([A-Za-z0-9_]+)")


def sites(text=None):
    """[(line, function, template, context)] for every refusal site in
    turn.rs (or ``text``), then start.rs; ``context`` is the site's line and
    the four before it."""
    if text is None:
        return (_sites(TURN.read_text(encoding="utf8"))
                + _sites(START.read_text(encoding="utf8"), "start::"))
    return _sites(text)


def _sites(text, prefix=""):
    lines = text.splitlines()
    out, function = [], None
    for number, line in enumerate(lines, 1):
        m = FN.match(line)
        if m:
            function = prefix + m.group(1)
        found = SITE.findall(line)
        if not found:
            if ("unsupported(" in line or "Stop::Unsupported(" in line) and not PLUMBING.search(line):
                raise ValueError(f"{prefix or 'turn.rs:'}{number}: a refusal without a literal reason: {line.strip()}")
            continue
        context = "\n".join(lines[max(0, number - 5):number])
        for template in found:
            out.append((number, function, template, context))
    return out


@functools.lru_cache(maxsize=None)
def pattern(template):
    """A regex matching the reasons a template produces."""
    parts = re.split(r"(\{[A-Za-z_][A-Za-z0-9_]*\})", template)
    return "^" + "".join(".+" if p.startswith("{") else re.escape(p) for p in parts) + "$"


def annotations():
    return json.loads(ANNOTATIONS.read_text(encoding="utf8"))


def classify(template, context="", table=None):
    """The first class whose ``match`` matches the template (and whose
    ``context``, if any, matches the site's source lines), or None."""
    for entry in (table if table is not None else annotations())["classes"]:
        if re.search(entry["match"], template) and re.search(entry.get("context", ""), context):
            return entry
    return None


def pinned():
    return json.loads(PIN.read_text(encoding="utf8"))


def by_family(pin):
    """{family: [reasons]} of the pinned refusals, aggregated over each
    family's scenes (families whose scenes all replay clean are left out)."""
    out = {}
    for family, named in sorted(pin["scenes"].items()):
        reasons = sorted({r for r in named.values() if r is not None})
        if reasons:
            out[family] = reasons
    return out


def template_for(reason, templates):
    """The template that produced ``reason``: a literal one if it is equal,
    else the matching template with the most literal text (``{op} effect``
    never claims ``cone effect``)."""
    matching = [t for t in templates if re.match(pattern(t), reason)]
    if not matching:
        return None
    return max(matching, key=lambda t: (t == reason, len(re.sub(r"\{[A-Za-z_][A-Za-z0-9_]*\}", "", t))))


def reached_by(template, templates, pin=None):
    """{reason: [families]} of the pinned reasons this template produced."""
    out = {}
    for family, reasons in by_family(pin or pinned()).items():
        for reason in reasons:
            if template_for(reason, templates) == template:
                out.setdefault(reason, []).append(family)
    return out


def inventory():
    table, pin = annotations(), pinned()
    rows, missing = [], []
    found = sites()
    templates = sorted({t for _, _, t, _ in found})
    for line, function, template, context in found:
        entry = classify(template, context, table)
        if entry is None:
            missing.append(f"turn.rs:{line} {template!r}")
            continue
        rows.append(dict(line=line, function=function, template=template, cls=entry["id"],
                         reached=reached_by(template, templates, pin)))
    if missing:
        raise ValueError("refusal sites without an inventory class (add one to "
                         "migration/refusals_annotations.json):\n  " + "\n  ".join(missing))
    return table, pin, rows


def esc(text):
    return text.replace("|", "\\|")


def known(cls, reason):
    """The ``known`` entry of a per-value class for a concrete reason."""
    return next((k for k in cls.get("known", []) if k["reason"] == reason), None)


def render():
    table, pin, rows = inventory()
    classes = {c["id"]: c for c in table["classes"]}
    used = {}
    for row in rows:
        used.setdefault(row["cls"], []).append(row)
    unused = [c["id"] for c in table["classes"] if c["id"] not in used]
    if unused:
        raise ValueError("inventory classes that match no site: " + ", ".join(unused))
    problems = []
    for cls in table["classes"]:
        if cls["scope"] not in table["scopes"]:
            problems.append(f"{cls['id']}: unknown scope {cls['scope']!r}")
        for note in cls.get("known", []):
            if not any(re.match(pattern(row["template"]), note["reason"]) for row in used[cls["id"]]):
                problems.append(f"{cls['id']}: known reason {note['reason']!r} matches none of its sites")
            if note["scope"] not in table["scopes"]:
                problems.append(f"{cls['id']}: unknown scope {note['scope']!r}")
    reached = sorted({(f, reason) for f, reasons in by_family(pin).items() for reason in reasons})
    scenes = sum(len(named) for named in pin["scenes"].values())
    refusing = sum(1 for named in pin["scenes"].values() for r in named.values() if r is not None)
    by_reason = {}
    for family, reason in reached:
        by_reason.setdefault(reason, []).append(family)
    lines = []
    for reason, families in sorted(by_reason.items()):
        template = template_for(reason, {row["template"] for row in rows})
        site = next((row for row in rows if row["template"] == template), None)
        if site is None:
            problems.append(f"pinned reason {reason!r} matches no refusal site")
            continue
        cls = classes[site["cls"]]
        note = known(cls, reason)
        if "known" in cls and note is None:
            problems.append(f"pinned reason {reason!r} is not listed under {cls['id']}'s known reasons")
            continue
        scope, owner = (note or cls)["scope"], (note or cls).get("owner", "")
        lines.append(f"| `{esc(reason)}` | {', '.join(families)} | {cls['id']} | {scope} | {esc(owner)} |")
    if problems:
        raise ValueError("refusal inventory:\n  " + "\n  ".join(problems))
    out = [
        "# Kernel turn refusals",
        "",
        "Generated by `python migration/refusals.py write` from `native/src/turn.rs`, `native/src/start.rs`",
        "`migration/refusals_annotations.json` and the ratchet pin `migration/refusals_reached.json`.",
        "Do not edit by hand: `tests/test_native_ratchet.py` fails when this file is stale.",
        "",
        "Every site below stops the kernel turn with `kernel_bridge.Unsupported` (`start::` sites:",
        "the start request, with an `unsupported` reply); nothing falls",
        "back to the Python reference. Sites are listed by kernel function and reason (not line, so",
        "an unrelated edit to turn.rs leaves this file current); `python migration/refusals.py sites`",
        "prints them with line numbers. Reference lines are in `scripts/` unless a path is given.",
        "",
        "## Scopes",
        "",
    ]
    for scope, text in table["scopes"].items():
        out.append(f"- **{scope}**: {text}")
    out += [
        "",
        "## Reached by the ratchet grid",
        "",
        "The refusal ratchet (`tests/test_native_ratchet.py`) records each scene live on",
        "`roster.step` and replays it on `kernel_bridge.turn`. Each scene's reason (or null for a",
        "clean replay) is pinned in `migration/refusals_reached.json`; the pin may only shrink,",
        "and a scene that refuses without its pinned reason fails, even when another scene of its",
        "family pins that reason. The table aggregates the pin by scene family.",
        "",
        "To shrink it after porting a refusal: run `python migration/refusals.py ratchet` (it",
        "prints the scene refusals that are gone), set those scenes to null in the pin (or rerun",
        "with `--write`), then run `python migration/refusals.py write`. When two branches each",
        "shrink the pin, the later merge keeps only the refusals both still reach.",
        "",
        f"Scene families: {len(pin['scenes'])}. Scenes: {scenes}, {refusing} refusing. "
        f"Pinned (family, reason) pairs: {len(reached)}.",
        "",
        "| Reason | Scene families | Class | Scope | Owner |",
        "| --- | --- | --- | --- | --- |",
        *lines,
        "",
        "## Classes",
        "",
    ]
    for cls in table["classes"]:
        out += [f"### {cls['id']}", "", f"Scope: **{cls['scope']}**."]
        if cls.get("owner"):
            out.append(f"Owner: {cls['owner']}.")
        out += ["", cls["reference"], ""]
        if cls.get("known"):
            out += ["| Reason | Scope | Owner | Reference |", "| --- | --- | --- | --- |"]
            for note in cls["known"]:
                out.append(f"| `{esc(note['reason'])}` | {note['scope']} | {esc(note.get('owner', ''))} | "
                           f"{esc(note['reference'])} |")
            out.append("")
        out += ["| Function | Reason | Sites | Reached by the grid |", "| --- | --- | --- | --- |"]
        seen = {}
        for row in used[cls["id"]]:
            seen.setdefault((row["function"], row["template"]), []).append(row)
        for (function, template), group in seen.items():
            hit = "; ".join(f"`{esc(k)}` ({', '.join(v)})" for k, v in sorted(group[0]["reached"].items())) or "no"
            out.append(f"| `{function}` | `{esc(template)}` | {len(group)} | {hit} |")
        out.append("")
    counts = {scope: 0 for scope in table["scopes"]}
    for row in rows:
        counts[classes[row["cls"]]["scope"]] += 1
    out += ["## Totals", "", f"Sites: {len(rows)}.", ""]
    out += [f"- {scope}: {n}" for scope, n in counts.items() if n]
    return "\n".join(out) + "\n"


def ratchet(exe, write=False, allow_new=False):
    sys.path[:0] = [str(ROOT / "tests")]
    import test_native_ratchet as grid

    reached, problems = grid.run(exe, log=lambda line: print(line, file=sys.stderr))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    new, gone, changed = grid.compare(reached, pinned())
    for family, name, reason in new:
        print(f"new: {family}:{name}: {reason}")
    for family, name, reason in gone:
        print(f"gone: {family}:{name}: {reason}")
    if changed:
        before, after = set(grid.labels(pinned()["scenes"])), set(grid.labels(reached))
        for family, name in sorted(after - before):
            print(f"scene added: {family}:{name}")
        for family, name in sorted(before - after):
            print(f"scene removed: {family}:{name}")
    if not write:
        return 0
    if new and not allow_new:
        print("refusing to add refusals to the pin without --allow-new", file=sys.stderr)
        return 1
    new = dict(scenes=reached)
    PIN.write_text(json.dumps(new, indent=1) + "\n", encoding="utf8")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("write")
    sub.add_parser("check")
    sub.add_parser("sites")
    run = sub.add_parser("ratchet")
    run.add_argument("--exe", type=Path)
    run.add_argument("--write", action="store_true")
    run.add_argument("--allow-new", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "write":
        OUT.write_text(render(), encoding="utf8", newline="\n")
        return 0
    if args.command == "sites":
        table = annotations()
        for line, function, template, context in sites():
            entry = classify(template, context, table)
            where = "start.rs" if function and function.startswith("start::") else "turn.rs"
            print(f"{where}:{line}	{function}	{entry['id'] if entry else '(none)'}	{template}")
        return 0
    if args.command == "check":
        if OUT.read_text(encoding="utf8") != render():
            print("migration/REFUSALS.md is stale: run python migration/refusals.py write", file=sys.stderr)
            return 1
        return 0
    exe = args.exe
    if exe is None:
        sys.path[:0] = [str(ROOT / "tests")]
        import native_gate

        exe = native_gate.kernel()
    return ratchet(exe, args.write, args.allow_new)


if __name__ == "__main__":
    sys.exit(main())
