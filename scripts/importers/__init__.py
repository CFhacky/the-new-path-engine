"""Plug-in registry for converters that make Codex rows executable.

Each module in this package converts one vendored source (vendor/<name>/) into
the engine's rule and effect definitions (scripts/abilities.py), the way
scripts/d35e_import.py does for D35E. A module exposes:

    NAME = "prc8"                       # status label: "<NAME>_converted"
    def codex_converted(edition, family, book, name) -> bool
    def codex_gap(edition, family, book, name) -> str | None   # optional

codex_converted is true only when the row compiles to an executable rule.
codex_gap names the specific reason a matched row does not compile (the
unsupported idiom, primitive or field), so failures are recorded per entry.
Adding a converter needs no edit outside its own module: corpus_coverage.py
and codex_bindings.py discover every module listed here at import time.
"""

import importlib
import pkgutil

_LOADED = None


def converters():
    global _LOADED
    if _LOADED is None:
        found = []
        for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
            if info.name.startswith("_"):
                continue
            module = importlib.import_module(f"{__name__}.{info.name}")
            if hasattr(module, "NAME") and hasattr(module, "codex_converted"):
                found.append(module)
        _LOADED = found
    return _LOADED


def status(edition, family, book, name):
    """Return (status, gap) for a Codex row no earlier adapter covers."""
    gaps = []
    for module in converters():
        if module.codex_converted(edition, family, book, name):
            return f"{module.NAME}_converted", None
        gap = getattr(module, "codex_gap", None)
        reason = gap(edition, family, book, name) if gap else None
        if reason:
            gaps.append(f"{module.NAME}: {reason}")
    return None, "; ".join(gaps) or None


# --- sheet opt-in -------------------------------------------------------------
#
# A character sheet uses a converted entry by naming the converter key under
# "abilities", exactly as it does for D35E:
#
#   "Cone of Cold":    {"prc8_spell": "Cone of Cold", "params": {...}}
#   "Energy Ray":      {"psionic": "Energy Ray", "params": {"level": 5, ...}}
#   "Mountain Hammer": {"maneuver": "Mountain Hammer", "params": {...}}
#   "Eldritch Blast":  {"prc8": "Eldritch Blast", "family": "spell", "params": {...}}
#   "Flame Strike":    {"templeplus": "Flame Strike", "params": {...}}
#   "Fire Bolt":       {"5e_spell": "Fire Bolt", "params": {...}}
#   "Longsword":       {"5e_weapon": "Longsword", "params": {...}}
#   "Broadsword":      {"gurps_gear": "Broadsword", "params": {...}}
#
# Each returns (rules, receipts, castings). rules maps label -> rule; a GURPS
# trait or item can yield more than one rule (its modifiers and its attack).


def _three(result):
    rule, receipt = result[0], result[1]
    casting = result[2] if len(result) > 2 else None
    return rule, receipt, casting


def _spell_casting(receipt):
    if "spell_level" in receipt and "concentration" in receipt:
        return dict(level=receipt["spell_level"], concentration=receipt["concentration"])
    return None


def _prc8_spell(name, params, raw):
    from . import prc8_spells
    return _three(prc8_spells.compile_entry(name, raw.get("family", "spell"), **params))


def _psionic(name, params, raw):
    from . import prc8_psionics
    params = dict(params)
    level = params.pop("level")
    rule, receipt = prc8_psionics.compile_power(name, level, **params)
    return rule, receipt, prc8_psionics.casting(receipt)


def _maneuver(name, params, raw):
    from . import prc8_tob
    rule, receipt = prc8_tob.compile_maneuver(name, **params)
    return rule, receipt, None


def _prc8_other(name, params, raw):
    from . import prc8_othersystems
    rule, receipt = prc8_othersystems.compile_entry(raw["family"], name, **params)
    return rule, receipt, None


def _templeplus(name, params, raw):
    from . import templeplus
    params = dict(params)
    level = params.pop("level")
    rule, receipt = templeplus.compile_spell(name, level, **params)
    return rule, receipt, templeplus.casting(receipt)


def _dnd5e_spell(name, params, raw):
    from . import dnd5e
    rule, receipt = dnd5e.compile_spell(name, **params)
    return rule, receipt, None


def _dnd5e_weapon(name, params, raw):
    from . import dnd5e
    rule, receipt = dnd5e.compile_weapon(name, **params)
    return rule, receipt, None


def _gcs(kind):
    def run(name, params, raw):
        from . import gcs_gurps
        fn = getattr(gcs_gurps, "compile_" + kind)
        rules, receipt = fn(name, **params)
        return rules, receipt, None
    return run


# key -> (compile function, extra allowed raw keys, needs a 3.5 or hybrid sheet)
SHEET_KEYS = {
    "prc8_spell": (_prc8_spell, {"family"}, True),
    "psionic": (_psionic, set(), True),
    "maneuver": (_maneuver, set(), True),
    "prc8": (_prc8_other, {"family"}, True),
    "templeplus": (_templeplus, set(), True),
    "5e_spell": (_dnd5e_spell, set(), False),
    "5e_weapon": (_dnd5e_weapon, set(), False),
    "gurps_trait": (_gcs("trait"), set(), False),
    "gurps_gear": (_gcs("gear"), set(), False),
    "gurps_skill": (_gcs("skill"), set(), False),
    "gurps_technique": (_gcs("technique"), set(), False),
    "gurps_spell": (_gcs("spell"), set(), False),
}


def sheet_key(raw):
    """The converter key a sheet ability names, or None."""
    if not isinstance(raw, dict):
        return None
    keys = [k for k in SHEET_KEYS if k in raw]
    if len(keys) > 1:
        raise ValueError("ability names more than one converter: " + ", ".join(keys))
    return keys[0] if keys else None


def compile_sheet_entry(label, raw, system):
    """Compile one sheet ability. Returns ({label: rule, ...}, receipt, casting)."""
    key = sheet_key(raw)
    fn, extra, native = SHEET_KEYS[key]
    if native and system not in ("35", "hybrid"):
        raise ValueError(f"{key} requires a 3.5 or hybrid sheet")
    unexpected = set(raw) - {key, "params"} - extra
    if unexpected:
        raise ValueError(f"unexpected {key} override: " + ", ".join(sorted(unexpected)))
    result, receipt, casting = fn(raw[key], dict(raw.get("params", {})), raw)
    if isinstance(result, dict) and ("effects" in result or "time" in result):
        rules = {label: result}
    else:
        rules = {(label if i == 0 else f"{label}: {sub}"): rule
                 for i, (sub, rule) in enumerate(result.items())}
    for rule in rules.values():
        # The automatic (adaptive) fighter may use a converted ability a sheet
        # lists, in sheet order; a manual-only rule would never be cast.
        if rule.get("manual"):
            rule["adaptive_use"] = True
    receipt = dict(receipt) if isinstance(receipt, dict) else dict(source=str(receipt))
    # The report sorts and prints receipts by name, level and rounds.
    receipt.setdefault("name", raw[key])
    params = raw.get("params", {})
    receipt.setdefault("level", params.get("level", params.get("initiator_level", 0)))
    effects = [e for rule in rules.values() for e in rule.get("effects", [])]
    receipt.setdefault("rounds", max([e.get("turns", 0) for e in effects
                                      if isinstance(e.get("turns", 0), int)] or [0]))
    receipt.setdefault("converter", key)
    if casting is None:
        casting = _spell_casting(receipt)
    return rules, receipt, casting
