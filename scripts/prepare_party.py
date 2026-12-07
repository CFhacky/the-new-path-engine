"""Compile a roster in one call. Source documents and role decisions stay local."""

import argparse
import json
from pathlib import Path
from time import perf_counter

if __package__:
    from . import characters, conversion, sheets
else:
    import characters
    import conversion
    import sheets


def prepare(manifest, folder):
    start = perf_counter()
    path = Path(manifest).resolve()
    config = sheets.decode(path.read_text(encoding="utf-8-sig"))
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    records = []
    outputs = {}
    inputs = {path}

    def local(name):
        value = (path.parent / name).resolve()
        inputs.add(value)
        return value

    catalogs = [local(x) for x in config.get("catalogs", [])]
    references = config.get("references")
    if references and references != "registry":
        references = local(references)
    catalog = characters.open_references(references)
    bind_codex = config.get("bind_codex", False)
    if type(bind_codex) is not bool:
        raise ValueError("bind_codex must be a boolean")
    for item in config["characters"]:
        if set(item) - {"id", "sources", "overlay", "layout"}:
            raise ValueError("unknown manifest key")
        key = item["id"]
        if (
            key.lower() == "index"
            or any(p.stem.lower() == key.lower() for p in outputs)
            or not key.isascii()
            or not key.replace("-", "").replace("_", "").isalnum()
        ):
            raise ValueError("invalid id")
        target = folder / (key + ".json")
        if target in outputs:
            raise ValueError("duplicate id")
        reports = characters.compile_files(
            [local(p) for p in item["sources"]],
            local(item["overlay"]) if item.get("overlay") else None,
            local(item["layout"]) if item.get("layout") else None,
            catalogs,
            references=catalog,
            bind_codex=bind_codex,
        )
        outputs[target] = json.dumps(reports, indent=2, ensure_ascii=False) + "\n"
        outputs[target.with_suffix(".md")] = characters.render(reports)
        converted = conversion.report(reports)
        outputs[target.with_suffix(".conversion.json")] = (
            json.dumps(converted, indent=2, ensure_ascii=False) + "\n"
        )
        records.append(
            dict(
                id=key,
                ready=reports["ready"],
                coverage=reports["coverage"],
                excluded=reports["card"].get("omitted", []),
                errors=reports["errors"],
                unsupported=[f["field"] for f in converted["unsupported"]],
                unresolved=len(converted["unresolved"]),
                **({"codex_bindings": reports["codex_bindings"]} if bind_codex else {}),
            )
        )
    if not records:
        raise ValueError("empty roster")
    outputs[folder / "index.json"] = json.dumps(records, indent=2) + "\n"
    if any(p.resolve() in inputs for p in outputs):
        raise ValueError("would overwrite input")
    for p, body in outputs.items():
        p.write_text(body, encoding="utf8")
    print(json.dumps(dict(seconds=round(perf_counter() - start, 5), characters=records), indent=2))
    return all(x["ready"] for x in records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest")
    p.add_argument("output")
    args = p.parse_args()
    try:
        raise SystemExit(0 if prepare(args.manifest, args.output) else 2)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise SystemExit("Input error: " + str(exc))
