"""Bind an explicit sheet grant to an existing executable Codex rule."""

from copy import deepcopy
import hashlib
import json

if __package__:
    from . import abilities, rule_sources, transcribed, field_spells, combat_spells
else:
    import abilities, rule_sources, transcribed, field_spells, combat_spells


# Existing executable maneuver branches. Feats that use declaration or passive
# adapters keep their own grant and parameter conventions.
MANEUVERS = frozenset(
    {
        "Action Before Thought",
        "Diamond Defense",
        "Greater Insightful Strike",
        "Insightful Strike",
        "Iron Heart Focus",
        "Iron Heart Surge",
        "Mind Over Body",
        "Moment of Perfect Mind",
        "Pearl of Black Doubt",
        "Punishing Stance",
        "Quicksilver Motion",
        "Wall of Blades",
        "Zephyr Dance",
    }
) | transcribed.WEAPON_STRIKES
SPELLS = field_spells.SUPPORTED | combat_spells.SUPPORTED


def source_row(catalog, name, family):
    """Only bind an exact edition, book, and known source version."""
    if family == "spell":
        row = field_spells.records()[name.casefold()]
        book, page = row["source"], None
        expected = hashlib.sha256(row["text"].encode()).hexdigest()
    else:
        row = transcribed.sources()[name]
        book, page = row["book"], str(row.get("page") or "")
        expected = transcribed.maneuver_text_pins().get(name)
    rows = catalog.index.get(("35", rule_sources.key(name)), [])
    matches = [
        row
        for row in rows
        if row["fam"] == family
        and row.get("book") == book
        and (page is None or str(row.get("page") or "") == page)
    ]
    if len(matches) != 1:
        return None, "ambiguous source" if matches else "missing matching source"
    row = matches[0]
    full = row.get("full")
    if expected and (not full or hashlib.sha256(full.encode()).hexdigest() != expected):
        return None, "missing or changed pinned text"
    return row, "text match" if expected else "index match"


def receipt(label, name, family, row, evidence, status):
    digest = hashlib.sha256(
        json.dumps(row, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return dict(
        label=label,
        name=name,
        family=family,
        book=row["book"],
        page=row.get("page"),
        status=status,
        evidence=evidence,
        sha256=digest,
    )


def bind(card, patch, catalog):
    """Generate compiler inputs and receipts, excluding private reference text."""
    mapped = deepcopy(patch)
    outcomes = []
    system = card.get("system")
    if system not in ("35", "hybrid"):
        return mapped, outcomes
    candidates = {rule_sources.key(name): (name, "maneuver") for name in MANEUVERS}
    candidates.update({rule_sources.key(name): (name, "spell") for name in SPELLS})
    registered = {
        rule_sources.key(label)
        for label in (
            *card.get("abilities", {}),
            *card.get("library", {}),
            *card.get("passive_feats", {}),
        )
    }
    excluded = set(card.get("omitted", []))
    for label, spec in card.get("abilities", {}).items():
        selected = (
            spec if isinstance(spec, str) else spec.get("transcription", spec.get("template"))
        )
        if not isinstance(selected, str) or rule_sources.key(selected) not in candidates:
            continue
        name, family = candidates[rule_sources.key(selected)]
        row, evidence = source_row(catalog, name, family)
        if row is None:
            outcomes.append(
                dict(label=label, name=name, status="existing rule retained", evidence=evidence)
            )
        else:
            outcomes.append(receipt(label, name, family, row, evidence, "existing rule matched"))
    for label in card.get("features", []):
        identity = rule_sources.key(label)
        if identity in registered or label in excluded:
            continue
        if identity not in candidates:
            status = (
                "existing builtin retained"
                if label in abilities.BUILTINS
                else "no registered Codex adapter"
            )
            outcomes.append(dict(label=label, status=status))
            continue
        name, family = candidates[identity]
        row, status = source_row(catalog, name, family)
        if row is None:
            outcomes.append(dict(label=label, name=name, status=status))
            continue
        params = card.get("parameters", {}).get(label, {})
        if not isinstance(params, dict):
            outcomes.append(dict(label=label, name=name, status="expected named parameters"))
            continue
        try:
            if name in combat_spells.SUPPORTED:
                combat_spells.compile_spell(name, **params)
            elif family == "spell":
                field_spells.compile_spell(name, **params)
            else:
                transcribed.maneuver(name, **params)
        except (KeyError, TypeError, ValueError) as exc:
            outcomes.append(
                dict(label=label, name=name, status="requires valid parameters", detail=str(exc))
            )
            continue
        executable = dict(transcription=name, params=deepcopy(params))
        mapped.setdefault("abilities", {})[label] = executable
        registered.add(identity)
        outcomes.append(receipt(label, name, family, row, status, "bound"))
    return mapped, outcomes
