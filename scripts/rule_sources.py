"""Edition-specific source evidence for sheet compilation. Never executes source text."""

import argparse, base64, collections, gzip, hashlib, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = {
    "d&d 3.5e": "35",
    "d&d 4e": "4e",
    "d&d 5e": "5e",
    "gurps 4e": "gurps4",
    "pathfinder 1e": "pf1",
    "pathfinder 2e": "pf2",
    "pf1e": "pf1",
    "pf2e": "pf2",
}


def key(s):
    return " ".join(s.casefold().split())


def edition(s):
    return LABELS.get(key(s), key(s))


def registry():
    import importlib.util

    spec = importlib.util.spec_from_file_location("path_codex", ROOT / "codex/build_codex.py")
    c = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c)
    feats = json.loads((ROOT / "scripts/feats_srd35.json").read_text(encoding="utf8"))
    spells = json.loads((ROOT / "scripts/spells_srd35.json").read_text(encoding="utf8"))
    core_text = {
        "feat": {key(v["name"]): v["text"] for v in feats.values()},
        "spell": {key(v["name"]): v["text"] for v in spells.values()},
    }

    for spec in c._family_specs():
        fam = spec["id"]
        rows = c._rows_at_path(
            json.loads((ROOT / spec["json"]).read_text(encoding="utf8")), spec["entry_path"]
        )
        if len(rows) != spec["expected_count"]:
            raise ValueError("registry drift " + fam)
        for r in rows:
            yield dict(
                sys=r.get("system") or c._fam_sys(fam),
                fam=fam,
                name=r["name"],
                book=r.get("book"),
                page=r.get("page") or r.get("citation"),
                source=spec["json"],
                record=r,
                full=(
                    core_text[fam].get(key(r["name"]))
                    if fam in core_text and r.get("book") == "SRD 3.5"
                    else r.get("special_rules")
                ),
            )


def exported(path):
    data = Path(path).read_text(encoding="utf-8-sig")
    if data.lstrip().startswith("<"):
        m = re.search(r'<script\s+id="engine-data"\s+type="text/plain">([^<]+)</script>', data)
        if not m:
            raise ValueError("missing Codex payload")
        data = gzip.decompress(base64.b64decode(m[1].strip(), validate=True))
    rows = json.loads(data)
    if not isinstance(rows, list):
        raise ValueError("expected Codex row array")
    yield from rows


class Catalog:
    def __init__(self, rows):
        self.index = collections.defaultdict(list)
        self.counts = collections.Counter()
        for row in rows:
            system, name, family = (row[k] for k in ("sys", "name", "fam"))
            if not all(isinstance(x, str) and x.strip() for x in (system, name, family)):
                raise ValueError("missing edition, name or family")
            self.counts[system] += 1
            self.index[edition(system), key(name)].append(row)

    def evidence(self, system, name):
        hits = []
        for row in self.index.get((edition(system), key(name)), []):
            digest = hashlib.sha256(
                json.dumps(row, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            hits.append(
                dict(
                    system=row["sys"],
                    family=row["fam"],
                    name=row["name"],
                    book=row.get("book"),
                    page=row.get("page"),
                    source=row.get("source", "local export"),
                    sha256=digest,
                    has_full_text=bool(row.get("full")),
                )
            )
        return dict(
            name=name,
            system=system,
            status="missing" if not hits else "candidate" if len(hits) == 1 else "ambiguous",
            matches=hits,
        )


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    p = argparse.ArgumentParser()
    p.add_argument("--export", type=Path)
    p.add_argument("--system", default="35")
    p.add_argument("names", nargs="*")
    args = p.parse_args()
    catalog = Catalog(exported(args.export) if args.export else registry())
    print(
        json.dumps(
            dict(
                counts=catalog.counts,
                features=[catalog.evidence(args.system, x) for x in args.names],
            ),
            indent=2,
        )
    )
