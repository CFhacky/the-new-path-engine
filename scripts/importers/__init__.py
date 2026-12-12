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


def ordered():
    """Converters in status order: fight converters first, then SECONDARY
    ones (scripts/importers/noncombat.py), which convert only rows every
    fight converter has left as having no combat rule."""
    found = converters()
    return [m for m in found if not getattr(m, "SECONDARY", False)] + [
        m for m in found if getattr(m, "SECONDARY", False)]


def status(edition, family, book, name):
    """Return (status, gap) for a Codex row.
    A converter with ``codex_status`` names its own status (a non-combat
    record is "<module>_noncombat", and a "_partial" binding also returns
    its remaining mechanics). A matching, pinned translation records open
    source mechanics even if another adapter already supplies a fight rule."""
    from . import translated

    if (translated.codex_status(edition, family, book, name) == "translated_partial"
            and translated.codex_converted(edition, family, book, name)):
        return "translated_partial", translated.codex_gap(edition, family, book, name)

    gaps = []
    for module in ordered():
        gap = getattr(module, "codex_gap", None)
        if module.codex_converted(edition, family, book, name):
            named = getattr(module, "codex_status", None)
            label = named(edition, family, book, name) if named else None
            reason = gap(edition, family, book, name) if gap and label and label.endswith("_partial") else None
            return label or f"{module.NAME}_converted", reason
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


def _translated_boon(name, params, raw):
    from . import translated
    return translated.compile_boon(name, book=raw.get("book"), **params)


def _translated_focus(name, params, raw):
    from . import translated
    return translated.compile_focus(name, book=raw.get("book"), **params)


def _translated_ammunition(name, params, raw):
    from . import translated
    return translated.compile_ammunition(name, book=raw.get("book"), **params)


def _translated_gurps_weapon(name, params, raw):
    from . import translated
    return translated.compile_gurps_weapon(name, book=raw.get("book"), **params)


def _codex_spell(name, params, raw):
    from . import codex_dnd35_spell
    params = dict(params)
    level = params.pop("level")
    rule, receipt = codex_dnd35_spell.compile_entry(
        name, level, book=raw.get("book"), family=raw.get("family"), **params)
    return rule, receipt, codex_dnd35_spell.casting(receipt)


def _codex_subsystem(name, params, raw):
    from . import codex_dnd35_subsystems
    return codex_dnd35_subsystems.compile_entry(raw["family"], name, **params)


def _codex_feat(name, params, raw):
    from . import codex_dnd35_feat
    return codex_dnd35_feat.sheet_entry(name, params, raw)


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
    "codex_spell": (_codex_spell, {"book", "family"}, True),
    "codex_feat": (_codex_feat, {"book", "family"}, True),
    "codex_subsystem": (_codex_subsystem, {"family"}, True),
    "5e_spell": (_dnd5e_spell, set(), False),
    "5e_weapon": (_dnd5e_weapon, set(), False),
    "translated_boon": (_translated_boon, {"book"}, True),
    "translated_focus": (_translated_focus, {"book"}, True),
    "translated_ammunition": (_translated_ammunition, {"book"}, True),
    "translated_gurps_weapon": (_translated_gurps_weapon, {"book"}, False),
    "gurps_trait": (_gcs("trait"), set(), False),
    "gurps_gear": (_gcs("gear"), set(), False),
    "gurps_skill": (_gcs("skill"), set(), False),
    "gurps_technique": (_gcs("technique"), set(), False),
    "gurps_spell": (_gcs("spell"), set(), False),
}


def _listed_level(key, raw):
    """The unaltered spell's level: the Codex table's for codex_spell, else
    the sheet's "listed_level"."""
    if key == "codex_spell":
        from . import codex_dnd35_spell
        k = codex_dnd35_spell.find(raw[key], raw.get("book"), raw.get("family"))
        return codex_dnd35_spell.table()[k].get("spell_level")
    if key == "codex_subsystem":
        from . import codex_dnd35_subsystems
        k, entry = codex_dnd35_subsystems.find(raw["family"], raw[key])
        return (entry or {}).get("spell_level")
    return raw.get("listed_level")


def _metamagic(result, receipt, casting, feats, slot, base):
    """Alter a compiled spell or power with metamagic feats named by their
    Codex feat rows (codex_dnd35_feat kind "metamagic")."""
    from . import codex_dnd35_feat
    import importlib
    metamagic = importlib.import_module("metamagic")

    if not (isinstance(result, dict) and "effects" in result):
        raise ValueError("metamagic applies to a single spell or power rule")
    if type(base) is not int or type(slot) is not int:
        raise ValueError("metamagic needs the spell's listed level and the slot's spell_level")
    alterations, increase, pools, names = [], 0, {}, []
    for spec in feats:
        spec = {"feat": spec} if isinstance(spec, str) else dict(spec)
        if "rod" in spec:
            # A metamagic rod or item (codex_dnd35_items): no slot increase,
            # one daily use, and only on spells up to its level.
            from . import codex_dnd35_items
            rod = spec.pop("rod")
            if set(spec) - {"book"}:
                raise ValueError("a metamagic rod takes only rod and book")
            alteration, top, cost, _ = codex_dnd35_items.metamagic(rod, spec.get("book"))
            if base > top:
                raise ValueError(f"{rod} alters spells of level {top} or lower, not {base}")
            alterations.append(alteration)
            for pool, n in cost.items():
                pools[pool] = pools.get(pool, 0) + n
            names.append(rod)
            continue
        feat = spec.pop("feat")
        alteration, cost, extra = codex_dnd35_feat.metamagic(feat, spec.pop("book", None), **spec)
        alterations.append(alteration)
        increase += cost
        for pool, n in extra.items():
            pools[pool] = pools.get(pool, 0) + n
        names.append(feat)
    rule, slots = metamagic.alter(result, alterations, spell_level=base)
    # A feat's own slot cost (Sudden: none) replaces the generic increase;
    # heighten's raise is counted by alter().
    heightened = sum(a.get("to", base) - base for a in alterations if a["op"] == "heighten")
    if base + increase + heightened != slot:
        raise ValueError(f"metamagic {', '.join(names)} on a level {base} spell uses a "
                         f"level {base + increase + heightened} slot, not {slot}")
    rule["cost"] = dict(rule.get("cost", {}))
    for pool, n in pools.items():
        rule["cost"][pool] = rule["cost"].get(pool, 0) + n
    receipt = dict(receipt, spell_level=slot, metamagic=names)
    if casting:
        casting = dict(casting, level=slot)
    return rule, receipt, casting


def sheet_key(raw):
    """The converter key a sheet ability names, or None."""
    if not isinstance(raw, dict):
        return None
    keys = [k for k in SHEET_KEYS if k in raw]
    if len(keys) > 1:
        raise ValueError("ability names more than one converter: " + ", ".join(keys))
    return keys[0] if keys else None


def compile_sheet_entry(label, raw, system, *, native_attributes=None):
    """Compile one sheet ability. Returns ({label: rule, ...}, receipt, casting)."""
    key = sheet_key(raw)
    fn, extra, native = SHEET_KEYS[key]
    is_native_focus = key == "translated_focus" and system == "gurps4"
    if native and system not in ("35", "hybrid") and not is_native_focus:
        raise ValueError(f"{key} requires a 3.5 or hybrid sheet")
    unexpected = set(raw) - {key, "params", "metamagic", "listed_level"} - extra
    if unexpected:
        raise ValueError(f"unexpected {key} override: " + ", ".join(sorted(unexpected)))
    params = dict(raw.get("params", {}))
    if key == "translated_gurps_weapon":
        if system != "gurps4" or "st" in params:
            raise ValueError("translated_gurps_weapon requires a GURPS sheet and uses its ST")
        params["st"] = (native_attributes or {}).get("st")
    if is_native_focus:
        from . import translated
        attributes = native_attributes or {}
        will = attributes.get("will", attributes.get("iq"))
        result, receipt, casting = translated.compile_native_focus(
            raw[key], book=raw.get("book"), will=will, **params,
        )
    else:
        result, receipt, casting = fn(raw[key], params, raw)
    if raw.get("metamagic"):
        # params name the altered spell: spell_level is the slot it uses and
        # dc the unaltered spell's save DC (Heighten raises it).
        base = _listed_level(key, raw)
        # A power keeps its level: metapsionic feats cost power points instead.
        slot = params.get("spell_level", base if key == "codex_subsystem" else None)
        result, receipt, casting = _metamagic(result, receipt, casting, raw["metamagic"], slot, base)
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
