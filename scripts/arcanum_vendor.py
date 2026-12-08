"""Build vendor/arcanum-srd from a checkout of severeon/arcanum-srd-3.5e.

Copies the 38 condition entities (entities/condition/*.mdx), the operation
and constraint schemas and the README unmodified, and writes conditions.json:
each condition's frontmatter ``properties`` without the LLM-written
``enrichment`` block, parsed with PyYAML. Runtime code reads only the JSON
(the repository has no YAML dependency); tests re-derive it when PyYAML is
installed.

    python scripts/arcanum_vendor.py <checkout> --commit <sha> --date <iso>
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor" / "arcanum-srd"
COPIED = ("README.md", "schemas/_operation.schema.yaml", "schemas/_constraint.schema.yaml")


def conditions(folder):
    """Condition properties by name from the .mdx files in ``folder``."""
    import yaml

    out = {}
    for path in sorted(Path(folder).glob("*.mdx")):
        front = path.read_text(encoding="utf8").split("---", 2)[1]
        props = dict(yaml.safe_load(front)["properties"])
        props.pop("enrichment", None)
        out[props["name"]] = dict(props, file="condition/" + path.name)
    return out


def build(checkout, commit, commit_date):
    checkout = Path(checkout)
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "condition").mkdir(parents=True)
    (OUT / "schemas").mkdir()
    files = {}
    for path in sorted((checkout / "entities" / "condition").glob("*.mdx")):
        shutil.copyfile(path, OUT / "condition" / path.name)
    for rel in COPIED:
        shutil.copyfile(checkout / rel, OUT / rel)
    for path in sorted(OUT.rglob("*")):
        if path.is_file():
            files[path.relative_to(OUT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    data = conditions(OUT / "condition")
    (OUT / "conditions.json").write_text(
        json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf8")
    upstream = dict(
        repository="https://github.com/severeon/arcanum-srd-3.5e",
        commit=commit,
        commit_date=commit_date,
        fetched="2026-12-08",
        license="No licence file upstream; its README claims OGL 1.0a (see ../d35e/OGL.txt). "
                "Vendored by owner decision regardless of licence.",
        note="Files copied unmodified (sha256 below). conditions.json is derived by "
             "scripts/arcanum_vendor.py: frontmatter properties minus enrichment.",
        files=files,
    )
    (OUT / "UPSTREAM.json").write_text(json.dumps(upstream, indent=2) + "\n", encoding="utf8")
    return upstream


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkout")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--date", required=True)
    args = ap.parse_args()
    print(len(build(args.checkout, args.commit, args.date)["files"]), "files")


if __name__ == "__main__":
    main()
