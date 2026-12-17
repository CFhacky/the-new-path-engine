"""Verify the visible Notion copy of a native five-session milestone."""

import html
import re
from itertools import zip_longest


def _positions(lines):
    """Structural boundaries must be visible, not examples inside a fence or comment."""
    fence, hidden = None, []
    for i, line in enumerate(lines):
        s = line.strip()
        f = re.match(r"^(`{3,}|~{3,})(.*)$", s)
        if fence:
            if f and f[1][0] == fence[0] and len(f[1]) >= len(fence) and not f[2].strip():
                fence = None
            continue
        if not hidden and f:
            fence = f[1]
            continue
        blocked = bool(hidden)
        for tag in re.finditer(r"<!--|-->|<(/?)(details|pre|code|script|style|template|div|span)(?=[\s/>])[^>]*>", s, re.I):
            token = tag[0].lower()
            if token == "<!--":
                if not hidden or hidden[-1] != "comment":
                    hidden.append("comment")
            elif token == "-->":
                if hidden and hidden[-1] == "comment":
                    hidden.pop()
            elif hidden and hidden[-1] == "comment":
                continue
            elif tag[1]:
                if hidden and hidden[-1] == tag[2].lower():
                    hidden.pop()
            elif not token.endswith("/>"):
                # Opaque wrappers are not a supported location for a register boundary.
                hidden.append(tag[2].lower())
        if not blocked and not hidden:
            yield i, line


def _visible_lines(body):
    # Decode only the Notion representation. Never remove arbitrary HTML or text.
    for raw in body.splitlines():
        if raw.startswith(">"):
            raw = raw.removeprefix(">").removeprefix(" ")
        if raw.strip() in {"<quote>", "</quote>", "<p />", "<p/>", "<p>", "</p>"}:
            continue
        for segment in re.split(r"<br\s*/?>", raw, flags=re.I):
            segment = re.sub(r"<(?:b|strong)>([^<>]*)</(?:b|strong)>", r"\1", segment)
            segment = re.sub(r"\*\*([^*]+)\*\*", r"\1", segment)
            segment = html.unescape(segment)
            segment = re.sub(r"\\([\[\]_])", r"\1", segment)
            if segment.strip():
                yield segment.strip()


def verify_milestone(register_text: str, expected_markdown: str, ordinal: int) -> None:
    """Require one visible milestone with the exact ordered native content.

    A verified machine receipt by itself does not ensure the rendered index is faithful.
    Keep section order, headings, source coordinates, entries, punctuation and tags intact.
    """
    if type(ordinal) is not int or ordinal < 5 or ordinal % 5 or not expected_markdown.strip():
        raise ValueError("A fifth close and its native milestone are required")
    window = ordinal // 5
    lines = register_text.splitlines()
    visible = list(_positions(lines))
    markers = [i for i, s in visible if s == f"## Five-session milestone {window}"]
    cursors = [(i, int(s[-6:])) for i, s in visible if re.fullmatch(r"U2 CLOSE CURSOR [0-9]{6}", s)]
    if len(markers) != 1 or len(cursors) != 1:
        raise ValueError(f"Expected one visible milestone {window} and one visible register cursor")
    start, (end, latest) = markers[0], cursors[0]
    if latest < ordinal or start >= end:
        raise ValueError("Milestone is outside the verified register range")
    if latest > ordinal:
        next_close = re.compile(rf"### Played close {ordinal+1} (?:-|—) [\w:-]+$")
        heads = [i for i, s in visible if start < i < end and next_close.fullmatch(s)]
        if len(heads) != 1:
            raise ValueError("Cannot identify where this window ends and the next played close begins")
        end = heads[0]
    actual = _visible_lines("\n".join(lines[start+1:end]))
    expected = _visible_lines(expected_markdown)
    for n, (want, have) in enumerate(zip_longest(expected, actual), start=1):
        if want != have:
            raise ValueError(f"Visible milestone {window} differs at nonblank line {n}: "
                             f"expected {want!r}, found {have!r}")
