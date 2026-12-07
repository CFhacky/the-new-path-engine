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
            cursor=(
                turns[index].get("cursor")
                if index < len(turns)
                else (turns[-1].get("cursor") if turns else None)
            ),
            logged_faces_before_turn=(
                None
                if turns and "cursor" in turns[0]
                else sum(len(t.get("dice", [])) for t in turns[:index])
            ),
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
        native_sha256=digest(Path(exe)) if Path(exe).is_file() else None,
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


def paired(engine, run, inputs, exe, *, scope="simulation", directory=None):
    """Capture both attempts, including failures before a result exists."""
    from contextlib import nullcontext
    import traceback

    attempts = []
    results = []
    for native in (False, True):
        with engine.event_trace.capture() as trace:
            try:
                with engine.clock.native(exe, scope) if native else nullcontext():
                    result = run()
                results.append(result)
                trace["result"] = result
            except Exception as exc:
                trace["failure"] = dict(
                    side="native" if native else "python",
                    type=type(exc).__name__,
                    message=str(exc),
                    traceback=traceback.format_exc(),
                )
            attempts.append(
                dict(
                    turns=trace["checkpoints"],
                    initial=trace.get("initial"),
                    result=trace.get("result"),
                    failure=trace.get("failure"),
                )
            )
    compare(*attempts, inputs, exe, directory=directory)
    return results[-1], len(attempts[0]["turns"])
