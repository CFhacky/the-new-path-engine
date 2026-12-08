"""Build vendor/d35e-community from a checkout of landryan/FVTT_D35E_Community_SRD.

The community SRD stores one Foundry document per JSON file (SRD/<pack>/*.json),
with embedded documents (an actor's items, a table's results) as their own
files keyed "!actors.items!<actor>.<item>". The converter reads the D35E NeDB
layout (one record per line, embedded documents inline, fields under "data"),
so this script reassembles each pack into that layout and nothing else:

- every top-level document becomes one line, in file-name order;
- each embedded document is put back, in file-name order, into its parent's
  list (actors.items -> "items", tables.results -> "results", ...), replacing
  the list of ids the parent file carries;
- "system" is renamed "data" on every document (Foundry v10 renamed it);
- folder documents (UI only) are dropped and counted;
- an embedded id whose file is keyed under another parent of the pack is
  resolved to that file's document (counted as shared_embedded).

No field value is changed. Packs over 40 MB are stored gzip -9 with mtime 0;
UPSTREAM.json records the sha256 of the uncompressed bytes.

    python scripts/d35e_vendor.py <checkout> --commit <sha>
"""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor" / "d35e-community"
REPOSITORY = "https://github.com/landryan/FVTT_D35E_Community_SRD"
LIMIT = 40 * 1024 * 1024


def _rename(doc):
    if "system" in doc:
        doc = {("data" if k == "system" else k): v for k, v in doc.items()}
    return doc


def assemble(folder):
    """The pack's NeDB lines and the number of folder documents dropped."""
    top, embedded, folders = [], [], 0
    for path in sorted(folder.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf8"))
        collection = doc.get("_key", "!items!").split("!")[1]
        if collection == "folders":
            folders += 1
        elif "." in collection:
            embedded.append((collection.split(".", 1)[1], doc))
        else:
            top.append(_rename(doc))
    by_id = {doc["_id"]: doc for doc in top}
    filled = set()
    for field, doc in embedded:
        parent_id = doc["_key"].split("!")[2].split(".")[0]
        parent = by_id[parent_id]
        if (parent_id, field) not in filled:
            parent[field] = []
            filled.add((parent_id, field))
        parent[field].append(_rename(doc))
    # Some upstream actors list embedded ids whose files are keyed under
    # another actor of the same pack (the export kept one file per id). Those
    # ids are resolved to that file's document, first by file name.
    by_child = {}
    for field, doc in embedded:
        by_child.setdefault((field, doc["_id"]), _rename(doc))
    shared = 0
    for parent in top:
        for field in {f for f, _ in embedded}:
            ids = parent.get(field)
            if isinstance(ids, list) and (parent["_id"], field) not in filled:
                resolved = [by_child.get((field, i), i) if isinstance(i, str) else i for i in ids]
                shared += sum(isinstance(i, str) for i in ids)
                parent[field] = resolved
    lines =[json.dumps(doc, ensure_ascii=False, separators=(",", ":")) for doc in top]
    return ("\n".join(lines) + "\n").encode("utf8"), folders, shared


def build(checkout, commit, commit_date):
    srd = Path(checkout) / "SRD"
    packs = OUT / "packs"
    if packs.exists():
        shutil.rmtree(packs)
    packs.mkdir(parents=True)
    meta = {}
    for folder in sorted(p for p in srd.iterdir() if p.is_dir()):
        data, folders, shared = assemble(folder)
        name = folder.name + ".db"
        stored = name
        if len(data) > LIMIT:
            stored += ".gz"
            (packs / stored).write_bytes(gzip.compress(data, 9, mtime=0))
        else:
            (packs / stored).write_bytes(data)
        meta[name] = dict(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
                          stored=stored, folders_dropped=folders,
                          shared_embedded=shared)
    shutil.copyfile(Path(checkout) / "README.md", OUT / "UPSTREAM-README.md")
    upstream = dict(
        repository=REPOSITORY,
        branch="main",
        commit=commit,
        commit_date=commit_date,
        fetched="2026-12-08",
        license="No licence file upstream; its README accepts only OGL 1.0a SRD content "
                "(see ../d35e/OGL.txt). Vendored by owner decision regardless of licence.",
        note="Built by scripts/d35e_vendor.py from SRD/<pack>/*.json: embedded documents "
             "inlined (shared ids resolved), system renamed data, folder documents dropped. sha256 is of the "
             "uncompressed NeDB bytes.",
        packs=meta,
    )
    (OUT / "UPSTREAM.json").write_text(json.dumps(upstream, indent=2) + "\n", encoding="utf8")
    return upstream


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkout")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--date", required=True)
    args = ap.parse_args()
    up = build(args.checkout, args.commit, args.date)
    for name, m in up["packs"].items():
        print(f"{name:34} {m['bytes']:>10} {m['stored']}")


if __name__ == "__main__":
    main()
