"""Index of the hand translations, one module per family."""

import re

from . import maneuvers

BOOKS = {
    "power": None,          # two books: see POWER_BOOKS
    "maneuver": "Tome of Battle",
    "mystery": "Tome of Magic (Shadow Magic)",
    "utterance": "Tome of Magic (Truename Magic)",
    "soulmeld": "Magic of Incarnum",
    "vestige": "Tome of Magic (Pact Magic)",
}
POWER_BOOKS = ("Expanded Psionics Handbook", "Complete Psionic")


def _families():
    out = {"maneuver": maneuvers.M}
    try:
        from . import powers
        out["power"] = powers.P
    except ImportError:
        pass
    for fam, mod in (("mystery", "mysteries"), ("utterance", "utterances"),
                     ("soulmeld", "soulmelds"), ("vestige", "vestiges")):
        try:
            module = __import__(f"{__package__}.{mod}", fromlist=["T"])
            out[fam] = module.T
        except ImportError:
            pass
    return out


FAMILY_TABLES = _families()


def norm_text(name):
    return name.casefold().replace("’", "'")


def norm(name):
    return re.sub(r"[^a-z0-9]", "", norm_text(name))


def book_ok(family, book):
    if family == "power":
        return book in POWER_BOOKS
    return BOOKS.get(family) == book


def lookup(family, name):
    """(rule or Gap, omits) for a row, or None when not translated."""
    values = FAMILY_TABLES.get(family, {})
    value = values.get(name)
    if value is None:
        want = norm(name)
        for k, v in values.items():
            if norm(k) == want:
                value = v
                break
    if value is None:
        return None
    if isinstance(value, tuple):
        return value[0], list(value[1])
    return value, []


def names():
    return {(f, n) for f, values in FAMILY_TABLES.items() for n in values}
