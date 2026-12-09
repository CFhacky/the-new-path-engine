"""Common checkpoint and source validation for the GM's read-only table tools."""

import hashlib
import json
from urllib.parse import urlsplit


def validate_context(value):
    """Return a checkpoint with an explicit universe, lane, and stable ID."""
    if not isinstance(value, dict) or set(value) != {"universe", "lane", "id"}:
        raise ValueError("context requires universe, lane, and id")
    if any(not isinstance(part, str) or not part.strip() or part != part.strip()
           for part in value.values()):
        raise ValueError("checkpoint identifiers must be nonempty text")
    return dict(value)


def source_reference(sources, key, context, *, require_context=False):
    """Return a supplied source citation, rejecting conflicting checkpoint scope."""
    if not isinstance(sources, dict) or not isinstance(key, str) or key not in sources:
        raise ValueError("a cited source is missing")
    ref = sources[key]
    required = {"kind", "url", "locator"}
    if not isinstance(ref, dict) or not required <= ref.keys():
        raise ValueError("a source requires kind, url, and locator")
    if any(not isinstance(ref[field], str) or not ref[field].strip() for field in required):
        raise ValueError("source fields must be nonempty text")
    parsed = urlsplit(ref["url"])
    if parsed.scheme == "https":
        if not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("cite a stable HTTPS URL without embedded credentials")
    elif parsed.scheme != "fixture" or not parsed.path:
        raise ValueError("cite a stable HTTPS URL or a named test fixture")
    if "context" in ref:
        if validate_context(ref["context"]) != context:
            raise ValueError("source checkpoint does not match the request")
    elif require_context:
        raise ValueError("checkpoint evidence requires an explicit source context")
    return {"id": key, **{field: ref[field] for field in ("kind", "url", "locator")}}


def evidence_digest(value):
    """Hash normalized JSON bytes for replay and readback checks."""
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()
