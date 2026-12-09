"""Regenerate data/codex_gurps4/ from the owner's private Codex export.

    python -m scripts.importers.codex_gurps4_lib.build --export <engine_data.json>

Reads every GURPS 4e row of the six families, and writes:

* creatures.json - a fight card for every statblock that parses (statblock.py);
* rules.json     - every hand translation (translations.py) with the sha256 of
                   its row's full text;
* gaps.json      - the named reason for every other row.

Rows the GCS converter (gcs_gurps.py) already makes executable stay with it
and appear in none of the tables. The export's text is read here and never
written: the tables hold numbers, rule templates, names and digests only.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    __package__ = "scripts.importers.codex_gurps4_lib"

from . import CREATURES, DATA, EDITION, FAMILIES, GAPS, RULES, key, text_digest
from . import statblock, translations
from .. import codex_gurps4, gcs_gurps

DURATION = re.compile(r"\d+ (?:seconds?|minutes?|hours?)", re.I)
ONE_SECOND = {"1 second", "one second", "1 to 3 seconds"}

SPELL_REASONS = {
    "needs primitive: knockback": ["Air Jet", "Shape Air", "Hold Fast"],
    "needs primitive: blinding attack resisted by HT": ["Sand Jet", "Mud Jet", "Snow Jet",
                                                         "Light Jet"],
    "needs primitive: stun or deafness resisted by HT": ["Sound Jet", "Thunderclap"],
    "needs primitive: radiation dose": ["Radiation Jet"],
    "needs primitive: armor-ignoring untyped damage": ["Deathtouch"],
    "needs primitive: GURPS attribute modifier": ["Might", "Grace", "Vigor", "Wisdom",
                                                   "Strengthen Will"],
    "needs primitive: pain and stun immunity": ["Resist Pain"],
    "needs primitive: energy resistance modifier": ["Resist Fire", "Resist Cold",
                                                     "Resist Lightning", "Resist Acid",
                                                     "Resist Sound", "Resist Water"],
    "needs primitive: DR against one kind of attacker (ethical category)": [
        "Protection from (Ethical Category)"],
    "needs primitive: halved Move and Dodge": ["Slow"],
    "needs primitive: helplessness that ends when the subject is struck": ["Mass Daze",
                                                                            "Mass Sleep"],
    "needs primitive: control of the subject's actions by the caster": [
        "Charm", "Loyalty", "Possession", "Control Limb", "Mass Suggestion", "Suggestion",
        "Levitation", "Command"],
    "needs primitive: resistance by another spell's skill": ["Ward", "Reflect", "Great Ward",
                                                              "Dispel Magic", "Suspend Spell",
                                                              "Counterspell"],
    "needs primitive: blocking spell limited to a damage type": ["Deflect Energy",
                                                                  "Flameturning"],
    "needs primitive: single-attack PD or DR bonus": ["Block", "Hardiness", "Forest Defense"],
    "needs primitive: skipped turns (time displacement)": ["Timeslip", "Timeslip Other"],
    "needs primitive: blocking spell resisted by the attacker": ["Fumble"],
    "needs primitive: GURPS vision penalty in an area (engine clouds are d20 concealment)": [
        "Darkness", "Fog", "Smoke", "Sandstorm", "Gloom", "Mystic Mist", "Blackout"],
    "needs primitive: barrier": ["Force Wall", "Force Dome", "Utter Dome", "Wall of Wind",
                                 "Astral Block"],
    "needs primitive: knockdown and footing": ["Grease", "Ice Slick", "Earthquake"],
    "needs primitive: suffocation": ["Choke", "Devitalize Air"],
    "needs primitive: burning damage that armor protects against (typed packet with DR)": [
        "Rain of Fire", "Fire Cloud", "Spark Cloud"],
    "needs primitive: size change": ["Enlarge", "Shrink", "Enlarge Other", "Shrink Other"],
    "needs primitive: alternate form": ["Body of Air", "Body of Water", "Body of Flames",
                                        "Body of Shadow", "Body of Wind", "Shapeshifting",
                                        "Shapeshift Others", "Steelwraith", "Body of Metal"],
    "needs primitive: insubstantial state": ["Ethereal Body"],
    "needs primitive: fright check": ["Terror", "Panic", "Fear"],
    "needs primitive: forced movement away from the caster": ["Turn Spirit", "Turn Zombie",
                                                               "Repel", "Lure"],
    "needs primitive: extra maneuver per turn": ["Great Haste"],
    "needs primitive: heal to full HP": ["Great Healing"],
    "needs primitive: drain of HP or FP to the caster": ["Steal Health", "Steal Vitality",
                                                         "Steal Energy"],
    "needs primitive: removal from the fight (petrified, entombed or suspended)": [
        "Flesh to Stone", "Flesh to Ice", "Entombment", "Suspended Animation"],
    "needs primitive: die-roll modifier (Bless, Curse)": ["Bless", "Curse"],
    "needs primitive: binding attack": ["Capturing Vines", "Undergrowth Ambush", "Icy Touch"],
    "needs primitive: area damage only while moving": ["Razor Grass"],
    "needs primitive: missile immunity or reflection": ["Missile Shield", "Reverse Missiles"],
    "needs primitive: contest against the attacker's DX": ["Bladeturning"],
    "needs primitive: FP pool restore": ["Lend Energy", "Share Energy", "Recover Energy"],
    "affects inanimate objects only": ["Shatter", "Rive", "Explode", "Disintegrate",
                                       "Shatterproof", "Fasten"],
    "needs primitive: guided floating missile": ["Ball of Lightning"],
    "needs primitive: summoned ally": ["Skull-Spirit"],
    "needs primitive: poison": ["Poison"],
    "needs primitive: barrier": ["Force Wall"],
    "source: spell range not stated": ["Woodfall"],
    "needs primitive: weapon created by a spell": ["Blade of Grass"],
    "needs primitive: GURPS skill modifier": ["Climbing", "Jump", "Locksmith", "Keen (Sense)",
                                              "Alertness", "Freedom", "Wallwalker"],
}
SPELL_REASON = {name: reason for reason, names in SPELL_REASONS.items() for name in names}

TRAIT_REASONS = {
    "needs primitive: extra maneuver per turn": ["Altered Time Rate"],
    "needs primitive: affliction (resisted, non-damaging attack)": ["Affliction"],
    "needs primitive: binding attack": ["Binding"],
    "needs primitive: fright check": ["Terror"],
    "needs primitive: grapple then contest damage": ["Constriction Attack"],
    "needs primitive: per-weapon damage modifier": ["Striking ST", "Arm ST", "Weapon Master"],
    "needs primitive: insubstantial state": ["Insubstantiality", "Shadow Form"],
    "needs primitive: regeneration and healing rate": ["Regeneration", "Rapid Healing",
                                                        "Very Rapid Healing", "Regrowth",
                                                        "Healing", "Slow Healing", "Unhealing"],
    "needs primitive: GURPS HP, consciousness or death-check modifier": [
        "Hard to Kill", "Hard to Subdue", "Supernatural Durability", "Unkillable",
        "Easy to Kill", "High Pain Threshold", "Low Pain Threshold", "Fragile",
        "Injury Tolerance", "Hemophilia"],
    "needs primitive: reroll of any roll": ["Luck", "Super Luck", "Unluckiness", "Destiny"],
    "needs primitive: self-control roll": ["Berserk", "Bad Temper", "Bloodlust",
                                            "Combat Paralysis", "Cowardice", "Overconfidence",
                                            "Post-Combat Shakes", "Pacifism", "Impulsiveness"],
    "needs primitive: alternate form": ["Alternate Form", "Shapeshifting", "Morph", "Growth",
                                         "Shrinking", "Stretching"],
    "needs primitive: extra limb attacks": ["Extra Arms"],
    "needs primitive: attacker skill modifier": ["Chameleon", "Silence"],
    "needs primitive: telekinesis or mental attack": ["Telekinesis", "Mind Control",
                                                       "Possession", "Warp", "Neutralize",
                                                       "Leech", "Create", "Control", "Illusion",
                                                       "Static", "Obscure", "Temperature Control",
                                                       "Infectious Attack", "Lifebane"],
    "needs primitive: spellcasting power": ["Magery", "Magic Resistance", "Mana Damper",
                                            "Mana Enhancer", "Power Investiture", "True Faith"],
}
TRAIT_REASON = {name: reason for reason, names in TRAIT_REASONS.items() for name in names}


def flat(text):
    text = re.sub(r"-\n", "", text or "")
    return re.sub(r"\s*\n\s*", " ", text)


def cast_time(full):
    own = re.split(r"\n(?:Items?)\n", full or "")[0]
    m = re.search(r"Time to cast:\s*([^.]*)", flat(own))
    return m[1].strip() if m else "1 second"


def spell_gap(row):
    k = (row.get("f") or {}).get("spell_class", "")
    name = row["name"]
    if k == "Information":
        return "no fight-turn effect: Information spell"
    if k == "Enchantment":
        return "no fight-turn effect: item enchantment"
    if name in SPELL_REASON:
        return SPELL_REASON[name]
    if k == "Area":
        return ("source: area spell effect only in the description (no hand translation; "
                "persistent areas are supported)")
    if k == "Blocking":
        return "needs primitive: spell roll as an active defense"
    t = cast_time(row.get("full"))
    if t.casefold() not in ONE_SECOND:
        # only a bare duration is kept; anything longer is the source's prose
        m = DURATION.fullmatch(t.strip())
        if not m:
            return ("needs primitive: casting time that varies with the energy or subject "
                    "(fixed multi-second casting is supported)")
        return (f"source: effect only in the description (no hand translation; the {m[0]} "
                "casting time is supported)")
    return SPELL_REASON.get(name, "no fight-turn effect (utility spell)")


def trait_gap(row, gcs_tag):
    name = row["name"]
    if name in TRAIT_REASON:
        return TRAIT_REASON[name]
    if gcs_tag and gcs_tag.startswith("needs primitive"):
        return gcs_tag
    return "no fight-turn effect (social, sensory, background or self-control trait)"


def translation(row):
    if row["fam"] == "gurps_spell":
        return translations.SPELLS.get(row["name"])
    return translations.OTHER.get((row["fam"], row["name"]))


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").casefold()).strip("-")


def fighter_names(rows):
    counts = Counter(slug(r["name"]) for r in rows)
    out = {}
    for r in rows:
        base = slug(r["name"])
        if counts[base] > 1:
            book = slug(re.sub(r"^GURPS\s+", "", r.get("book") or ""))[:24].strip("-")
            base = f"{base}-{book}"
        out[key(r["fam"], r.get("book"), r["name"])] = base + "-g4"
    return out


def build(rows):
    rows = [r for r in rows if r["fam"] in FAMILIES and
            gcs_gurps._scripts("rule_sources").edition(r["sys"]) == EDITION]
    gcs_results = {}
    for r in rows:
        gcs_results[key(r["fam"], r.get("book"), r["name"])] = gcs_gurps.convert_row(
            r["fam"], r.get("book"), r["name"])
    names = fighter_names([r for r in rows if r["fam"] == "gurps_creature"])
    rules, creatures, gaps = {}, {}, {}
    for r in rows:
        k = key(r["fam"], r.get("book"), r["name"])
        gcs = gcs_results[k]
        if gcs and gcs["status"] == "converted":
            continue
        full = r.get("full")
        if r["fam"] == "gurps_creature":
            if not full:
                gaps[k] = "source: no full text in the export"
                continue
            if (r["fam"], r["name"]) in translations.VERDICTS:
                gaps[k] = translations.VERDICTS[(r["fam"], r["name"])]
                continue
            try:
                card = statblock.creature_card(r, slug_name=names[k],
                                               hand=translations.CREATURES.get(r["name"]))
            except statblock.Unsupported as exc:
                gaps[k] = exc.tag
                continue
            creatures[k] = dict(sha256=text_digest(full), fighter=names[k], card=card)
            continue
        item = translation(r)
        if item is not None:
            codex_gurps4.compile_item(item, item["sample"])
            rules[k] = dict(sha256=text_digest(full), family=r["fam"], book=r.get("book"),
                            name=r["name"], params=item["params"], sample=item["sample"],
                            limits=item.get("limits", {}), rule=item["rule"],
                            omitted=item.get("omitted", []))
            continue
        tag = (gcs or {}).get("tag")
        if (r["fam"], r["name"]) in translations.VERDICTS:
            gaps[k] = translations.VERDICTS[(r["fam"], r["name"])]
        elif r["fam"] == "gurps_spell":
            gaps[k] = spell_gap(r)
        elif r["fam"] == "gurps_trait":
            gaps[k] = trait_gap(r, tag)
        else:
            gaps[k] = tag or "source: no rule in the text"
    return rules, creatures, gaps


def write(rules, creatures, gaps):
    DATA.mkdir(parents=True, exist_ok=True)
    for path, table in ((RULES, rules), (CREATURES, creatures), (GAPS, gaps)):
        path.write_text(json.dumps(dict(sorted(table.items())), indent=1, ensure_ascii=False)
                        + "\n", encoding="utf8")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--export", type=Path, required=True)
    args = p.parse_args(argv)
    rule_sources = gcs_gurps._scripts("rule_sources")
    rules, creatures, gaps = build(list(rule_sources.exported(args.export)))
    write(rules, creatures, gaps)
    print(json.dumps(dict(rules=len(rules), creatures=len(creatures), gaps=len(gaps),
                          top_gaps=Counter(gaps.values()).most_common(15)), indent=1))


if __name__ == "__main__":
    main()
