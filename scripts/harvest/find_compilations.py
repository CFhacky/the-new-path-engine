"""Local discovery only. Emit paths, evidence labels and counts without book text."""

import argparse, collections, json, os, re, zipfile
from pathlib import Path

if __package__:
    from ..rule_sources import exported, edition
else:
    from rule_sources import exported, edition

LABEL = re.compile(
    r"(?i)pathfinder|(?<![a-z0-9])pf[12]e?(?![a-z0-9])|(?:dnd|d&d)[ _-]*4|4th[ _-]*edition|fourth[ _-]*edition|(?<![a-z0-9])4e(?![a-z0-9])"
)
TEXT = {".md", ".txt", ".json", ".jsonl", ".csv", ".html", ".htm", ".yaml", ".yml"}


def inspect(path):
    tags = set()
    if LABEL.search(str(path)):
        tags.add("path hint")
    if path.suffix.lower() in TEXT:
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            head = f.read(65536)
        if LABEL.search(head):
            tags.add("text hint")
        if (
            path.name.lower() in ("engine_data.json", "engine_reference.html")
            or 'id="engine-data"' in head
            or (head.lstrip().startswith("[") and '"fam"' in head and '"sys"' in head)
        ):
            counts = collections.Counter(edition(x["sys"]) for x in exported(path))
            return dict(path=str(path), kind="Codex", counts=counts)
    elif path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            hits = [
                n
                for n in z.namelist()
                if LABEL.search(n)
                or Path(n).name.lower() in ("engine_data.json", "engine_reference.html")
            ]
        if hits:
            return dict(path=str(path), kind="archive hints", members=hits)
    if tags:
        return dict(path=str(path), kind=sorted(tags))


def scan(root):
    if root.is_file():
        paths = [root]
    elif root.is_dir():

        def fail(exc):
            raise exc

        paths = (
            Path(base) / name for base, dirs, files in os.walk(root, onerror=fail) for name in files
        )
    else:
        raise FileNotFoundError(root)
    for path in paths:
        if path.is_symlink() or not path.is_file():
            continue
        try:
            result = inspect(path)
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, EOFError) as exc:
            result = dict(path=str(path), error=type(exc).__name__)
        if result:
            yield result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("roots", type=Path, nargs="+")
    for root in p.parse_args().roots:
        for row in scan(root):
            print(json.dumps(row))
