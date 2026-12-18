"""Clean source text for Codex rows whose own text is damaged.

Some Codex rows carry OCR-damaged or truncated text: stat-block labels
dropped, digits misread ("+4" scanned as "44"), side-by-side columns
interleaved. The owner's sourcebook folder (I:/Sourcebooks: ``_text`` and
``_md`` OCR of the same books, often more than one scan) frequently holds a
clean copy of the same block. A converter's ``repair`` command finds that
copy, checks that it is the same entry (the same Hit Dice and hit points, the
same name, totals that agree with the row), and records it here.

The repaired text is book text, so it is PRIVATE: it lives only in
``<New-Path_Engine>/private/source-repairs/<converter>.json`` (or the folder
named by NEW_PATH_SOURCE_REPAIRS) and never in git. A converter's committed
table records only the parsed numbers plus two receipts: the sha256 of the
Codex row's own text (as before) and the sha256 and file/line of the repair
text it was parsed from.

Store format: {row key: {"row_sha256", "text", "source"}}. An entry applies
only while the row's text still hashes to ``row_sha256``.

Where no clean copy exists (every scan of the page is damaged the same way),
the block is read by hand from the rendered page image and stored the same
way under a source that begins "hand correction" (codex_dnd35_creature.HAND,
codex_gurps3e.HAND). A converter's ``repair`` command keeps those entries.
"""

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCEBOOKS = Path(os.environ.get("NEW_PATH_SOURCEBOOKS", "I:/Sourcebooks"))


def folder():
    return Path(os.environ.get("NEW_PATH_SOURCE_REPAIRS", ROOT / "private" / "source-repairs"))


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def path(converter):
    return folder() / f"{converter}.json"


def load(converter):
    """{row key: entry} for one converter, or {} when the private store is absent."""
    p = path(converter)
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf8"))


def save(converter, entries):
    p = path(converter)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dict(sorted(entries.items())), indent=1, ensure_ascii=False) + "\n",
                 encoding="utf8")


def entry(row_text, text, source):
    return dict(row_sha256=digest(row_text), text=text, source=source)


def applies(item, row_text):
    """True when a stored repair was made for this exact row text."""
    return bool(item) and item.get("row_sha256") == digest(row_text or "")


def receipt(item):
    """The committed receipt of a repair: hash and location, never the text."""
    return dict(sha256=digest(item["text"]), source=item["source"])


def relative(file):
    """A sourcebook path relative to the sourcebook folder, with forward slashes."""
    try:
        return Path(file).resolve().relative_to(SOURCEBOOKS.resolve()).as_posix()
    except ValueError:
        return Path(file).as_posix()


@lru_cache(maxsize=8)
def corpus(subfolders, normalise=None):
    """{path: text} for every .md/.txt file under the given sourcebook subfolders."""
    out = {}
    for sub in subfolders:
        base = SOURCEBOOKS / sub
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.suffix.lower() not in (".md", ".txt") or not p.is_file():
                continue
            try:
                text = p.read_text(encoding="utf8", errors="replace")
            except OSError:
                continue
            out[str(p)] = normalise(text) if normalise else text
    return out


def line_of(text, offset):
    return text.count("\n", 0, offset) + 1
