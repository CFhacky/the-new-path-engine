"""Copy an upstream checkout into vendor/<name>/ and pin it.

    python scripts/importers/other_editions_lib/vendor.py NAME URL COMMIT SRC_ROOT SUBDIR [EXTRA ...]

Copies SRC_ROOT/SUBDIR (and each EXTRA file) byte for byte into vendor/NAME/,
keeping relative paths, then writes UPSTREAM.json with the URL, the commit and
a SHA-256 per file. Nothing is rewritten. Run it from a clean upstream
checkout at COMMIT; it never fetches anything itself.
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def pin(target, url, commit, note=""):
    files = {}
    for path in sorted(p for p in target.rglob("*") if p.is_file()):
        rel = path.relative_to(target).as_posix()
        if rel == "UPSTREAM.json":
            continue
        files[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    meta = dict(url=url, commit=commit, files=files)
    if note:
        meta["note"] = note
    (target / "UPSTREAM.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n",
                                          encoding="utf8")
    return meta


def main(argv):
    name, url, commit, src, subdir, *extra = argv
    src = Path(src)
    target = ROOT / "vendor" / name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(src / subdir, target / subdir)
    for rel in extra:
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, target / rel)
    meta = pin(target, url, commit)
    print(name, len(meta["files"]), "files")


if __name__ == "__main__":
    main(sys.argv[1:])
