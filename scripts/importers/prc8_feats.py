"""PRC8 feats (vendor/prc8) as engine rules and machine-checkable prerequisites.

Sources, all pinned in vendor/prc8/UPSTREAM.json:

* ``2das/feat.2da``: one row per feat, with its prerequisite columns
  (MINSTR..MINCHA, MINATTACKBONUS, MINSPELLLVL, PREREQFEAT1/2, OrReqFeat0-4,
  REQSKILL/ReqSkillMinRanks x2, MinLevel/MinLevelClass, MaxLevel,
  MinFortSave, PreReqEpic) and SPELLID for activated feats;
* ``skills.2da`` and ``classes.2da`` to name the skills and classes those
  columns point at;
* ``tlk/prc8_consortium.tlk.xml`` for display names;
* the NWScript feat scripts reached from ``EvalPRCFeats`` (passive feats) and
  the spells.2da impact scripts (activated feats). See prc8_feats_lib/effects.py.

A Codex feat row converts when its PRC feat's scripts map entirely onto
engine ``mod`` effects (scripts/abilities.py). Prerequisites are emitted for
every matched feat, whether or not its effect converts. Feats are never bound
automatically: a sheet's totals may already include them, so a sheet opts in
by placing the compiled rule in ``abilities`` (see ``sheet_ability``).
"""

from functools import lru_cache
import hashlib
import json
import re

if __package__:
    from .prc8_feats_lib import effects, index, source
else:  # pragma: no cover - script use
    from prc8_feats_lib import effects, index, source

NAME = "prc8_feats"
FAMILIES = ("feat", "epic_feat")
ABILITIES = (("MINSTR", "str"), ("MINDEX", "dex"), ("MINCON", "con"), ("MININT", "int"),
             ("MINWIS", "wis"), ("MINCHA", "cha"))
# feat.2da uses 99 in a minimum column to mean "cannot be selected at level-up"
# (granted only by a class or another feat), not a real score.
UNSELECTABLE = 99


class Unsupported(ValueError):
    """A PRC feat that does not compile. ``tag`` names the missing primitive,
    idiom or source field."""

    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag, self.detail = tag, detail


# --------------------------------------------------------------------------
# Names of rows the prerequisite columns point at
# --------------------------------------------------------------------------


def _split_label(label):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label or "").strip()


def feat_name(row):
    f = index.feats().get(source.number(row))
    return f["name"] if f else None


def skill_name(row):
    r = source.table("skills").get(source.number(row))
    if not r:
        return None
    return source.tlk_name(r.get("Name")) or _split_label(r.get("Label"))


def class_name(row):
    r = source.table("classes").get(source.number(row))
    if not r:
        return None
    return source.tlk_name(r.get("Name")) or _split_label(r.get("Label"))


# --------------------------------------------------------------------------
# Prerequisites
# --------------------------------------------------------------------------


def prerequisites(row):
    """Machine-checkable prerequisites from a feat.2da row's columns."""
    r = source.table("feat")[row]
    out = {}
    selectable = True
    abilities = {}
    for column, key in ABILITIES:
        n = source.number(r.get(column))
        if n is None:
            continue
        if n >= UNSELECTABLE:
            selectable = False
        else:
            abilities[key] = n
    if abilities:
        out["abilities"] = abilities
    bab = source.number(r.get("MINATTACKBONUS"))
    if bab is not None:
        if bab >= UNSELECTABLE:
            selectable = False
        else:
            out["bab"] = bab
    spell = source.number(r.get("MINSPELLLVL"))
    if spell is not None and spell < UNSELECTABLE:
        out["spell_level"] = spell
    feats = [feat_name(r.get(c)) for c in ("PREREQFEAT1", "PREREQFEAT2") if r.get(c)]
    if feats:
        out["feats"] = feats
    either = [feat_name(r.get(f"OrReqFeat{k}")) for k in range(5) if r.get(f"OrReqFeat{k}")]
    if either:
        out["any_feat"] = either
    skills = {}
    for col, ranks in (("REQSKILL", "ReqSkillMinRanks"), ("REQSKILL2", "ReqSkillMinRanks2")):
        if r.get(col) is not None:
            skills[skill_name(r[col])] = source.number(r.get(ranks)) or 0
    if skills:
        out["skills"] = skills
    level = source.number(r.get("MinLevel"))
    if level is not None:
        if r.get("MinLevelClass") is not None:
            out["class_level"] = {class_name(r["MinLevelClass"]): level}
        else:
            out["character_level"] = level
    top = source.number(r.get("MaxLevel"))
    if top is not None:
        out["max_character_level"] = top
    fort = source.number(r.get("MinFortSave"))
    if fort is not None:
        out["base_fort"] = fort
    if source.number(r.get("PreReqEpic")) == 1:
        out["epic"] = True
    if not selectable:
        out["selectable"] = False
    if any(v is None for v in out.get("feats", []) + out.get("any_feat", [])) or None in skills:
        raise Unsupported("source: prerequisite points at an unnamed row")
    return out


def check_prerequisites(prereq, card, feats=()):
    """Check prerequisites against a sheet card. Returns rows shaped like
    qualification.feat_audit's checks: requirement, status pass/fail/review."""
    owned = {index.flat(f) for f in feats}
    attrs = card.get("attributes", {})
    checks = []

    def minimum(label, actual, need):
        checks.append(dict(requirement=label, actual=actual, minimum=need,
                           status="review" if type(actual) is not int
                           else "pass" if actual >= need else "fail"))

    for key, need in prereq.get("abilities", {}).items():
        minimum(key.capitalize() + f" {need}", attrs.get(key), need)
    if "bab" in prereq:
        minimum(f"base attack bonus +{prereq['bab']}", card.get("bab"), prereq["bab"])
    for name in prereq.get("feats", []):
        checks.append(dict(requirement=name, status="pass" if index.flat(name) in owned else "fail"))
    if prereq.get("any_feat"):
        ok = any(index.flat(n) in owned for n in prereq["any_feat"])
        checks.append(dict(requirement="one of " + ", ".join(prereq["any_feat"]),
                           status="pass" if ok else "fail"))
    # Purchased ranks only (sheets.skill_ranks); a skill total is not ranks.
    ranks = {k.strip().casefold(): v for k, v in card.get("skill_ranks", {}).items()}
    for name, need in prereq.get("skills", {}).items():
        actual = ranks.get(name.casefold())
        checks.append(dict(requirement=f"{name} {need} ranks", ranks=actual, minimum=need,
                           status="review" if actual is None
                           else "pass" if actual >= need else "fail"))
    classes = {k.casefold(): v for k, v in card.get("classes", {}).items()}
    for name, need in prereq.get("class_level", {}).items():
        minimum(f"{name} level {need}", classes.get(name.casefold(), 0), need)
    total = sum(v for v in classes.values() if type(v) is int) if classes else None
    if "character_level" in prereq:
        minimum(f"character level {prereq['character_level']}", total, prereq["character_level"])
    if prereq.get("epic"):
        minimum("epic (character level 21)", total, 21)
    if "max_character_level" in prereq and type(total) is int:
        checks.append(dict(requirement=f"character level at most {prereq['max_character_level']}",
                           status="pass" if total <= prereq["max_character_level"] else "fail"))
    if prereq.get("choice_dependent"):
        checks.append(dict(requirement="varies with the chosen option: "
                           + ", ".join(prereq["choice_dependent"]), status="review"))
    for key in ("spell_level", "base_fort"):
        if key in prereq:
            checks.append(dict(requirement=f"{key.replace('_', ' ')} {prereq[key]}",
                               status="review"))
    if prereq.get("selectable") is False:
        checks.append(dict(requirement="granted by a class or feat, not selectable",
                           status="review"))
    return checks


# --------------------------------------------------------------------------
# Effects
# --------------------------------------------------------------------------


def _group(name, stat):
    return "prc8." + index.flat(name).replace(" ", "_") + "." + stat


def _rule_effects(name, found):
    """Engine effects for (stat, value, rounds, target) tuples, summed per
    stat, duration and target."""
    totals = {}
    for stat, value, turns, target in found:
        k = (stat, turns, target)
        totals[k] = totals.get(k, 0) + value
    out = []
    for (stat, turns, target), value in sorted(totals.items(), key=lambda kv: (
            kv[0][0], kv[0][1] or 0, kv[0][2])):
        if value == 0:
            continue
        e = dict(op="mod", stat=stat, value=value, group=_group(name, stat))
        if turns is None:
            e["until"] = "encounter"
        else:
            e.update(until="end", turns=turns)
        if target == "other":
            e["target"] = "other"
        out.append(e)
    return out


def _engine(name):
    """An engine module, reusing whichever copy is already loaded (tests put
    scripts/ on sys.path; corpus_coverage imports the scripts package)."""
    import importlib
    import sys

    for key in ("scripts." + name, name):
        if key in sys.modules:
            return sys.modules[key]
    try:
        return importlib.import_module("scripts." + name)
    except ImportError:
        return importlib.import_module(name)


def _validate(rule):
    validate_effect = _engine("abilities").validate_effect
    for e in rule["effects"]:
        validate_effect(e, {"slot1"})


# Toggle feats: PRC implements these as radial on/off modes (ft_poweratk.nss,
# the Expertise mode). The engine has the same trade-offs built in, declared
# per turn (plan "power_attack" / "expertise") and gated by a qualified SRD
# feat check, so the idiom maps the PRC row to that declaration.
TOGGLES = {
    "FEAT_POWER_ATTACK": dict(audit="Power Attack", declare="power_attack",
                              cap="per_swing_power_cap"),
    "FEAT_EXPERTISE": dict(audit="Combat Expertise", declare="expertise"),
}


def _toggle(f, r):
    for constant in f["constants"]:
        spec = TOGGLES.get(constant)
        if spec:
            receipt = dict(
                name=f["name"], row=f["row"], constants=f["constants"],
                source=f"vendor/prc8/{source.TRUNK_REL}2das/feat.2da@" + source.commit()[:12],
                sha256=hashlib.sha256(json.dumps(dict(row=r, toggle=spec), sort_keys=True)
                                      .encode()).hexdigest(),
                activation="declared each turn (engine trade-off)",
                scope="sheet opt-in; the engine checks the SRD prerequisites",
                kind="toggle",
            )
            return dict(toggle=spec), receipt
    return None


@lru_cache(maxsize=None)
def compile_row(row):
    """(rule, receipt) for a feat.2da row, or Unsupported. A toggle feat
    returns ({"toggle": spec}, receipt) instead of a rule."""
    f = index.feats().get(row)
    if f is None:
        raise Unsupported("source: unnamed feat row")
    r = source.table("feat")[row]
    toggle = _toggle(f, r)
    if toggle:
        return toggle
    constants = f["constants"]
    spell = source.number(r.get("SPELLID"))
    found, gaps, origin = [], [], None
    for constant in constants:
        if constant in effects.sites():
            sub, g = effects.passive(constant)
            found += sub
            gaps += g
            origin = "passive"
    if spell is not None and not found and not gaps:
        found, gaps, script = effects.activated(spell)
        origin = "activated: " + (script or "?")
    if origin is None:
        found, gap = effects.hooked(constants)
        if gap is not None:
            raise Unsupported(gap.tag, gap.detail)
        origin = "rule code" if found else None
    if origin is None:
        if f["named_by"].startswith("constant"):
            raise Unsupported("source: effect hard-coded in the NWN engine (no script)")
        raise Unsupported("source: no script tests this feat")
    if gaps:
        raise Unsupported(gaps[0].tag, gaps[0].detail)
    if not found:
        raise Unsupported("source: feat scripts apply no effect")
    if any(t is not None for _, _, t, _ in found):  # pragma: no cover - none in the source
        # Activated feats would need an action, uses-per-day pool and duration
        # contract; only passive encounter-long modifiers compile here.
        raise Unsupported("needs idiom: activated feat with a timed effect")
    rule = dict(time="initial", effects=_rule_effects(f["name"], found))
    if not rule["effects"]:
        raise Unsupported("source: feat bonuses cancel to zero")
    _validate(rule)
    receipt = dict(
        name=f["name"],
        row=row,
        constants=constants,
        source=f"vendor/prc8/{source.TRUNK_REL}2das/feat.2da@" + source.commit()[:12],
        scripts=sorted({s["file"] for c in constants for s in effects.sites().get(c, [])}),
        sha256=hashlib.sha256(json.dumps(dict(row=r, rule=rule), sort_keys=True)
                              .encode()).hexdigest(),
        activation="passive (" + origin + ")",
        kind="modifier",
        scope="modifiers for the whole encounter",
    )
    return rule, receipt


def compile_feat(name, family="feat"):
    """(rule, receipt) for a PRC feat matched by Codex name. The receipt also
    carries the feat's prerequisites."""
    tier, rows = index.match(family, name)
    if not rows:
        raise KeyError("no PRC8 feat " + name)
    failures = []
    for row in rows:
        try:
            rule, receipt = compile_row(row)
        except Unsupported as exc:
            failures.append(exc)
            continue
        receipt = dict(receipt, match=tier, prerequisites=family_prerequisites(rows))
        return rule, receipt
    # A family of per-choice rows reports the gap most of its rows share.
    tags = [exc.tag for exc in failures]
    raise max(failures, key=lambda exc: (tags.count(exc.tag), -tags.index(exc.tag)))


def prerequisites_or_none(row):
    try:
        return prerequisites(row)
    except Unsupported:
        return None


def family_prerequisites(rows):
    """Prerequisites shared by every row a Codex name matched. A family of
    per-choice rows (one per weapon, skill or rank) keeps the fields all rows
    agree on and names the ones that vary under ``choice_dependent``."""
    found = [p for p in (prerequisites_or_none(r) for r in rows) if p is not None]
    if not found:
        return None
    if len(found) == 1:
        return found[0]
    common = {k: v for k, v in found[0].items() if all(p.get(k) == v for p in found[1:])}
    varies = sorted({k for p in found for k in p} - set(common))
    if varies:
        common["choice_dependent"] = varies
    return common


def sheet_ability(name, family="feat"):
    """The inline ``abilities`` entry a sheet uses to opt in to a modifier
    feat."""
    rule, receipt = compile_feat(name, family)
    if receipt["kind"] != "modifier":
        raise ValueError(name + " is a toggle; use opt_in")
    return dict(rule, source="PRC8 " + receipt["name"] + " " + receipt["sha256"][:16])


def opt_in(card, name, *, label=None, family="feat"):
    """A copy of a sheet card that opts in to a converted feat.

    A modifier feat becomes an inline ``initial`` ability. A toggle feat adds
    the SRD feat to ``audit_feats`` (the engine certifies its prerequisites)
    and, for Power Attack, sets the per-swing cap to the card's BAB, as
    the PRC's own Power Attack is capped."""
    import copy

    card = copy.deepcopy(card)
    rule, receipt = compile_feat(name, family)
    if receipt["kind"] == "modifier":
        card.setdefault("abilities", {})[label or "PRC8 " + receipt["name"]] = sheet_ability(
            name, family)
        return card
    spec = rule["toggle"]
    audit = card.setdefault("audit_feats", [])
    if spec["audit"] not in audit:
        audit.append(spec["audit"])
    if spec.get("cap"):
        card[spec["cap"]] = max(1, int(card.get("bab", 0)))
    return card


# --------------------------------------------------------------------------
# Codex rows
# --------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _result(family, name):
    tier, rows = index.match(family, name)
    if not rows:
        return dict(status="unmatched", tag="source: no PRC8 feat of this name")
    prereq = family_prerequisites(rows)
    try:
        rule, receipt = compile_feat(name, family)
    except Unsupported as exc:
        return dict(status="unsupported", tag=exc.tag, detail=exc.detail, rows=rows,
                    prerequisites=prereq, match=tier)
    return dict(status="converted", rule=rule, receipt=receipt, rows=rows,
                prerequisites=prereq, match=tier)


def _covered_elsewhere(edition, family, book, name):
    """D35E keeps priority over this converter."""
    return _engine("d35e_import").codex_converted(family, book, name)


def codex_converted(edition, family, book, name):
    if edition != "35" or family not in FAMILIES:
        return False
    if _covered_elsewhere(edition, family, book, name):
        return False
    return _result(family, name)["status"] == "converted"


def codex_gap(edition, family, book, name):
    if edition != "35" or family not in FAMILIES:
        return None
    result = _result(family, name)
    if result["status"] == "converted":
        return None
    if result["status"] == "unmatched":
        return None
    return result["tag"]


def codex_prerequisites(edition, family, book, name):
    """Prerequisites for a Codex feat row, or None when no PRC feat matches."""
    if edition != "35" or family not in FAMILIES:
        return None
    return _result(family, name).get("prerequisites")


def convert_all(rows):
    """[(row, result)] for Codex rows of the target families."""
    out = []
    for row in rows:
        if row["family"] in FAMILIES:
            out.append((row, _result(row["family"], row["name"])))
    return out
