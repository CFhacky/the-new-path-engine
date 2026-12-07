"""Keep private first-difference evidence outside the repository."""

import hashlib, json, subprocess, tempfile
from pathlib import Path


def difference(a, b, path=()):
    if type(a) != type(b):
        return path
    if isinstance(a, dict):
        for key in dict.fromkeys([*a, *b]):
            if key not in a or key not in b:
                return path + (key,)
            found = difference(a[key], b[key], path + (key,))
            if found is not None:
                return found
    elif isinstance(a, (list, tuple)):
        for i, (x, y) in enumerate(zip(a, b)):
            found = difference(x, y, path + (i,))
            if found is not None:
                return found
        if len(a) != len(b):
            return path + (min(len(a), len(b)),)
    elif a != b:
        return path
    return None


def compare(expected, actual, inputs, exe, *, directory=None):
    """Pass ordered turns first, then endpoints. Cursor is at turn entry."""
    path = difference(expected, actual)
    if path is None:
        return
    index = path[1] if path[:1] == ("turns",) and len(path) > 1 else len(expected["turns"])

    def checkpoint(run):
        turns = run["turns"]
        return dict(
            logged_faces_before_turn=sum(len(t.get("dice", [])) for t in turns[:index]),
            turn=turns[index] if index < len(turns) else None,
            history=run,
        )

    root = Path(__file__).resolve().parents[1]
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = None
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    evidence = dict(
        path=path,
        inputs=inputs,
        revision=revision,
        native_sha256=digest(Path(exe)),
        scripts={p.name: digest(p) for p in sorted((root / "scripts").glob("*.py"))},
        expected=checkpoint(expected),
        actual=checkpoint(actual),
    )
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf8",
        prefix="new-path-divergence-",
        suffix=".json",
        dir=directory,
        delete=False,
    ) as f:
        json.dump(evidence, f, ensure_ascii=False, indent=2, default=str)
    raise ValueError(f"First difference {path!r}. Private replay evidence saved to {f.name}")
