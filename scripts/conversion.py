"""Conversion report and first-turn readiness for a compiled sheet.

The compiler already records every decision this report needs: blocking
errors, conflicts, overrides, translation candidates, inverse ranges, scope
exclusions, unparsed material and feat and Codex checks. This module only
gathers them per input field so a reviewer sees, for each source, what was
compiled, what is kept as record only, what awaits a reviewed target value and
what the compiler does not understand. It adds no conversion of its own.

    python scripts/conversion.py SHEET [SHEET ...] [--overlay F] [--layout F]
"""

import argparse
import copy
import json
import sys
from pathlib import Path
from time import perf_counter

if __package__:
    from . import characters, edition_import, sheets
else:
    import characters
    import edition_import
    import sheets

# Fields the compiler accepts but neither derives from nor executes. They are
# provenance or review aids; the report lists them so nobody mistakes them for
# rules the encounter honours.
RECORD_ONLY = frozenset(
    "source status scope notes reviewed edition_data legacy_saves native_hp progression source_dc".split()
)
NATIVE = ("35", "hybrid")


def _system(source):
    return edition_import.normalize(source).get("system")


def _fields(index, source, compiled):
    """Disposition of every top-level field of one input."""
    card = compiled["card"]
    conflicts = {e[len("conflicting "):] for e in compiled["errors"] if e.startswith("conflicting ")}
    overridden = {c["field"].split(".")[0] for c in compiled["changes"] if c["override"]}
    awaiting = {k[len("source."):] for k in compiled["suggestions"] if k.startswith("source.")}
    system = _system(source)
    rows = []
    for key in sorted(edition_import.normalize(source)):
        if key == "unparsed":
            row = dict(field=key, disposition="unsupported", detail="text the intake could not parse")
        elif key not in sheets.FIELDS:
            row = dict(field=key, disposition="unsupported", detail="unrecognized field")
        elif key.split(".")[0] in conflicts or key in conflicts:
            row = dict(field=key, disposition="unresolved", detail="conflicts with another input")
        elif key in awaiting:
            row = dict(
                field=key,
                disposition="unresolved",
                detail=f"{system} value kept as source evidence; needs a reviewed fused value",
            )
        elif key in RECORD_ONLY:
            row = dict(field=key, disposition="record only", detail="provenance or review aid, not executed")
        elif key in overridden:
            row = dict(field=key, disposition="overridden", detail="the overlay supplies the reviewed value")
        elif key in card or "native_" + key in card:
            row = dict(field=key, disposition="compiled")
        else:
            row = dict(field=key, disposition="unresolved", detail="absent from the compiled card")
        rows.append(dict(input=index, **row))
    return rows


def _unmapped_export(compiled):
    """Fields of a mapped export that its layout does not read."""
    if "layout" not in compiled:
        return []
    read = {tuple(path[:1]) for path in compiled["layout"]["fields"].values()}
    original = compiled["original_export"]
    out = []
    for key in sorted(original):
        if (key,) not in read:
            out.append(
                dict(input=0, stage="export", field=key, disposition="unsupported", detail="not read by the layout")
            )
        elif isinstance(original[key], dict):
            used = {tuple(p[:2]) for p in compiled["layout"]["fields"].values() if len(p) > 1}
            for sub in sorted(original[key]):
                if (key, sub) not in used:
                    out.append(
                        dict(
                            input=0,
                            stage="export",
                            field=key + "." + sub,
                            disposition="unsupported",
                            detail="not read by the layout",
                        )
                    )
    return out


def report(compiled):
    """Gather the compiler's own findings into one conversion report."""
    sources = compiled["sources"]
    if "layout" in compiled:
        fields = _unmapped_export(compiled)
        fields += _fields(0, sources[0], compiled)
        start = 1
    else:
        fields, start = [], 0
    for i, source in enumerate(sources[start:], start):
        fields += _fields(i, source, compiled)
    card = compiled["card"]
    unresolved = []

    def add(kind, item, detail=None):
        unresolved.append(dict(kind=kind, item=item, **({"detail": detail} if detail not in (None, {}, []) else {})))

    for e in compiled["errors"]:
        add("blocking", e)
    for k, v in compiled["suggestions"].items():
        add("translation candidate", k, v)
    for k, v in compiled["inverse_ranges"].items():
        if v is not None:
            add("inverse range", k, v)
    for n in compiled["notes"]:
        add("review note", n)
    for x in card.get("omitted", []):
        add("excluded by scope", x)
    for x in card.get("unparsed", []):
        add("unparsed", x)
    for c in compiled.get("feat_checks", []):
        if c["status"] != "pass":
            add("feat prerequisite", c["name"], c["status"])
    for b in compiled.get("codex_bindings", []):
        if b["status"] != "bound":
            add("codex binding", b["label"], b["status"])
    systems = sorted({str(_system(s)) for s in sources})
    return dict(
        name=card.get("name"),
        system=card.get("system"),
        input_systems=systems,
        ready=compiled["ready"],
        coverage=compiled["coverage"],
        inputs=compiled.get("inputs", []),
        executable=sorted(compiled["rules"]),
        fields=fields,
        unsupported=[f for f in fields if f["disposition"] == "unsupported"],
        unresolved=unresolved,
    )


ROOT = Path(__file__).resolve().parents[1]
# Real source rows already harvested into the reference layer, with the
# layout that reads them. Rows keep their book and page; no text is copied.
INDEXES = {
    "5e": ("reference/dnd5e_creature_index.json", "sources", "monsters", "dnd5e-creature"),
    "gurps4": ("reference/gurps_creature_index.json", "sources", "creatures", "gurps4-creature"),
    "adnd2": ("reference/ad2e_monster_index.json", None, "monsters", "adnd2-monster"),
    "4e": ("reference/dnd4e_creature_index.json", "sources", "monsters", "dnd4e-creature"),
}


def index_rows(edition):
    """Every harvested row for an edition, in index order."""
    path, outer, inner, _ = INDEXES[edition]
    data = json.loads((ROOT / path).read_text(encoding="utf8"))
    groups = data[outer] if outer else [data]
    return [row for group in groups for row in group[inner]]


def _integer(value):
    """A harvested row stores numbers as text; plain integers become numbers."""
    text = value.strip() if isinstance(value, str) else None
    if text and text.lstrip("-").isdigit() and len(text) < 10:
        return int(text)
    return value


def compile_row(edition, row, overlay=None):
    """Compile one harvested row through its committed layout, as ``compile_files`` would."""
    if __package__:
        from . import abilities
    else:
        import abilities
    layout_path = ROOT / "examples" / "characters" / "editions" / (INDEXES[edition][3] + ".layout.json")
    layout = json.loads(layout_path.read_text(encoding="utf8"))
    original = {k: _integer(v) for k, v in row.items()}
    mapped = edition_import.map_export(original, layout)
    empty = []
    for dest in layout["fields"]:
        *path, leaf = dest.split(".")
        parent = mapped
        for key in path:
            parent = parent[key]
        if parent[leaf] is None:
            del parent[leaf]
            empty.append(dest)
    result = abilities.validate(sheets.compile_sheet([mapped], overlay))
    result["notes"].extend("source row has no value for " + d for d in empty)
    result.update(layout=layout, original_export=original, inputs=[dict(file=layout_path.name)])
    result.setdefault("changes", [])
    return result


def first_turn(reports, actors, seed=0, scoped=True, plan=None, step=None):
    """Start the roster and take its first turn: ``(state, next_state, log)``.

    ``step`` defaults to the kernel turn (``kernel_bridge.default_step``),
    which fails closed without a kernel executable and raises
    ``kernel_bridge.Unsupported`` outside the kernel's slice; pass
    ``step=roster.step`` for the explicit Python rollback. Raises ValueError
    when a sheet is not ready.
    """
    if __package__:
        from . import kernel_bridge, roster
    else:
        import kernel_bridge, roster
    for r in reports:
        if not r["ready"]:
            raise ValueError("unresolved sheet " + str(r["errors"]))
    state = roster.start(copy.deepcopy(reports), actors, seed, scoped=scoped)
    after, log = (step or kernel_bridge.default_step)(copy.deepcopy(state), plan or {})
    return state, after, log


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sources", nargs="+")
    p.add_argument("--overlay")
    p.add_argument("--layout")
    args = p.parse_args()
    start = perf_counter()
    compiled = characters.compile_files(args.sources, args.overlay, args.layout)
    out = report(compiled)
    out["seconds"] = round(perf_counter() - start, 5)
    json.dump(out, sys.stdout, indent=2, ensure_ascii=False)
    print()
    return 0 if out["ready"] else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise SystemExit("Input error: " + str(exc))
