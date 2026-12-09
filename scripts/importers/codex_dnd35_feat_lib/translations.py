"""Hand translations of D&D 3.5 Codex feat rows into engine rules.

Each entry was written by reading the row's full text in the owner's private
Codex export and stating what the text grants in scripts/abilities.py terms.
No source text is kept here: only the engine rule, the parameters a sheet
supplies, and short notes in our own words. ``build.py`` stamps each entry
with the sha256 of the text it was read from, so a changed row is caught.

Entry fields (see build.py for the compiled table):

    kind     modifier | stance | activated | reaction
    rule     an abilities.py rule; "$name" values are bound from params/derive
    params   names the sheet supplies (sample values in ``sample``)
    derive   {param: formula over params}, e.g. bonus scaling with level
    pools    pools the feat itself grants (added by opt-in)
    needs    class pools the sheet must already have (turn undead, ...)
    scope    weapon | duel | condition: when the rule may be opted in
    omits    what the text also grants that the engine cannot express
    gap      instead of a rule: why the row does not convert

A feat's "+N to X" becomes an encounter-long ``mod``. Weapon-specific feats
(Weapon Focus and its kin) are exact only on a sheet whose attacks all use the
chosen weapon; opt-in checks that. "Designate an opponent" feats (Dodge) are
exact in a one-on-one fight, which is what fight.py runs per pairing.
"""


def _slug(name):
    import re

    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")


def mods(name, *pairs, until="encounter", turns=None):
    out = []
    for stat, value in pairs:
        e = dict(op="mod", stat=stat, value=value, group=f"codex.{_slug(name)}.{_slug(stat)}",
                 until=until)
        if turns is not None:
            e["turns"] = turns
        out.append(e)
    return out


def modifier(name, *pairs, **extra):
    return dict(kind="modifier", rule=dict(time="initial", effects=mods(name, *pairs)), **extra)


def weapon(name, *pairs, **extra):
    return modifier(name, *pairs, params=["weapon"], sample={"weapon": "Longsword"},
                    scope="weapon", **extra)


DAY = "day"
ROUND = "round"


def pool(key, n=1, reset=DAY, shared=False):
    return {key: dict(max=n, reset=reset, shared=shared)}


LUCK = "codex.luck_reroll"

T = {}


def add(key, entry):
    if key in T:
        raise ValueError("duplicate translation " + key)
    T[key] = entry


# ---------------------------------------------------------------- weapons
for book in ("SRD 3.5",):
    add(f"feat|{book}|Weapon Focus", weapon("Weapon Focus", ("accuracy", 1)))
    add(f"feat|{book}|Greater Weapon Focus", weapon("Greater Weapon Focus", ("accuracy", 1)))
    add(f"feat|{book}|Weapon Specialization", weapon("Weapon Specialization", ("bonus", 2)))
    add(f"feat|{book}|Greater Weapon Specialization",
        weapon("Greater Weapon Specialization", ("bonus", 2)))
add("epic_feat|Epic Level Handbook|Epic Weapon Focus", weapon("Epic Weapon Focus", ("accuracy", 2)))
add("feat|Complete_Warrior|Epic Weapon Focus", weapon("Epic Weapon Focus", ("accuracy", 2)))
add("epic_feat|Epic Level Handbook|Epic Weapon Specialization",
    weapon("Epic Weapon Specialization", ("bonus", 4),
           omits="ranged weapons get the bonus only within 30 feet"))
add("feat|Complete_Warrior|POWER CRITICAL", weapon("Power Critical", ("confirm", 4)))

# ---------------------------------------------------------------- defence
add("feat|SRD 3.5|Dodge", modifier("Dodge", ("ac", 1), scope="duel",
                                   omits="re-designating among several opponents"))
add("feat|SRD 3.5|Two-Weapon Defense",
    modifier("Two-Weapon Defense", ("ac", 1), scope="condition: wielding two weapons",
             omits="the larger bonus while fighting defensively or in total defense"))
add("feat|Complete_Warrior|GREATER TWO-WEAPON DEFENSE",
    modifier("Greater Two-Weapon Defense", ("ac", 3), scope="condition: wielding two weapons",
             omits="the larger bonus while fighting defensively or in total defense"))
add("feat|Complete_Warrior|Armor Skin", modifier("Armor Skin", ("ac", 1)))
add("feat|Complete_Arcane|DRACONIC SKIN", modifier("Draconic Skin", ("ac", 1)))
add("feat|Races_of_the_Dragon|DRACONIC SKIN", modifier("Draconic Skin", ("ac", 1)))
add("feat|Complete_Psionic|THRI-KREEN CARAPACE", modifier("Thri-Kreen Carapace", ("ac", 1)))
add("feat|Complete_Psionic|ILLITHID SKIN", modifier("Illithid Skin", ("ac", 1)))
add("feat|Complete_Warrior|PHALANX FIGHTING",
    modifier("Phalanx Fighting", ("ac", 1),
             scope="condition: heavy shield and light weapon",
             omits="the shield wall formed with adjacent allies"))
add("feat|PHB2|SHIELD SPECIALIZATION",
    modifier("Shield Specialization", ("ac", 1), scope="condition: the chosen shield type"))
add("feat|Magic_of_Incarnum|MIDNIGHT AUGMENTATION",
    dict(modifier("Midnight Augmentation", ("ac", "$essentia")), params=["essentia"],
         sample={"essentia": 2}, scope="duel", omits="the essentia point the feat grants"))
add("feat|Tome_of_Magic|WORD GIVEN FORM",
    modifier("Word Given Form", ("concealment", 50), scope="duel",
             omits="other consequences of total concealment"))

# ---------------------------------------------------------------- saves
add("feat|Complete_Arcane|MAGE SLAYER",
    modifier("Mage Slayer", ("will", 1),
             omits="threatened casters cannot cast defensively"))
for stat, label in (("fort", "FORTITUDE"), ("ref", "REFLEXES"), ("will", "WILL")):
    add(f"feat|Magic_of_Incarnum|CERULEAN {label}",
        dict(modifier("Cerulean " + label.title(), (stat, "$essentia")), params=["essentia"],
             sample={"essentia": 2}, omits="the essentia point the feat grants"))
add("feat|Complete_Scoundrel|Unbelievable Luck",
    dict(kind="modifier",
         rule=dict(time="initial", effects=[dict(op="mod", stat="$save", value=2,
                                                 group="codex.unbelievable_luck",
                                                 until="encounter")]),
         params=["save"], sample={"save": "will"}, pools=pool(LUCK, 2, shared=True),
         omits="the save is the one with the lowest base bonus: the sheet names it"))

# ---------------------------------------------------------------- stances
add("feat|Expanded_Psionics_Handbook|RECKLESS OFFENSE",
    dict(kind="stance",
         rule=dict(time="start", free=True,
                   effects=mods("Reckless Offense", ("accuracy", 2), ("ac", -4), until="start")),
         scope="condition: melee attacks",
         omits="taken every turn while opted in; the text lets you choose per attack action"))

# ---------------------------------------------------------------- activated
add("feat|Complete_Warrior|DIVINE MIGHT",
    dict(kind="activated",
         rule=dict(time="start", free=True, cost={"turn_undead": 1},
                   effects=mods("Divine Might", ("bonus", "$cha_bonus"), until="start")),
         params=["cha_bonus"], sample={"cha_bonus": 3}, needs=["turn_undead"]))
add("feat|Complete_Champion|Armor of God",
    dict(kind="activated",
         rule=dict(time="swift",
                   effects=mods("Armor of God", ("will", "$neg_base_will"), ("ac", "$base_will"),
                                until="start")),
         params=["base_will"], derive={"neg_base_will": "0 - base_will"},
         sample={"base_will": 5},
         omits="immediate action taken on your own turn"))

# ---------------------------------------------------------------- damage reduction
# DR N/- as a "dr" modifier (abilities DR_MOD).
add("feat|PHB2|DIVINE ARMOR",
    dict(kind="activated",
         rule=dict(time="swift", cost={"turn_undead": 1},
                   effects=mods("Divine Armor", ("dr", 5), until="start")),
         needs=["turn_undead"]))
add("feat|Complete_Warrior|Damage Reduction",
    modifier("Damage Reduction", ("dr", 3),
             omits="DR from items or nonpermanent magic should not stack: the engine adds all DR mods"))


def _level_scaled(name, stat_param, base, step, cap, sample_level=8, **extra):
    return dict(kind="activated",
                rule=dict(time="swift", cost={f"codex.{_slug(name)}": 1},
                          effects=mods(name, (stat_param, "$amount"), until="end", turns=10)),
                params=["character_level"], derive={"amount": f"min({cap}, {base} + character_level // {step})"},
                sample={"character_level": sample_level}, pools=pool(f"codex.{_slug(name)}"),
                **extra)


add("feat|Complete_Champion|AIR DEVOTION",
    _level_scaled("Air Devotion", "ac", 1, 4, 6,
                  omits="50% miss chance against thrown and projectile weapons"))
add("feat|Complete_Champion|PROTECTION DEVOTION",
    _level_scaled("Protection Devotion", "ac", 2, 4, 7, omits="the aura's bonus to allies"))
law = _level_scaled("Law Devotion", "$allocation", 0, 1, 0)
law["rule"]["effects"] = [dict(op="mod", stat="$allocation", value="$amount",
                               group="codex.law_devotion", until="end", turns=10)]
law.update(params=["character_level", "allocation"],
           derive={"amount": "3 + 2 * (character_level >= 10) + 2 * (character_level >= 15)"},
           sample={"character_level": 10, "allocation": "accuracy"},
           omits="reallocating the bonus each action: the sheet picks attack or AC once")
add("feat|Complete_Champion|LAW DEVOTION", law)
add("feat|Complete_Adventurer|ASCETIC MAGE",
    dict(kind="activated",
         rule=dict(time="swift", cost={"spell_slots": 1},
                   effects=mods("Ascetic Mage", ("accuracy", "$spell_level"),
                                ("bonus", "$spell_level"), until="start")),
         params=["spell_level", "weapon"], sample={"spell_level": 2, "weapon": "Unarmed"},
         needs=["spell_slots"], scope="weapon",
         omits="sorcerer and monk levels stacking for the monk AC bonus"))

# ---------------------------------------------------------------- saves (reactive)
add("feat|Complete_Divine|TRUE BELIEVER",
    dict(kind="reaction",
         rule=dict(time="pre_save", free=True, cost={"codex.true_believer": 1},
                   effects=[dict(op="save_bonus", value=2)]),
         pools=pool("codex.true_believer"), omits="using a relic of your deity"))
add("feat|PHB2|DIVINE FORTUNE",
    dict(kind="reaction",
         rule=dict(time="pre_save", cost={"turn_undead": 1},
                   effects=[dict(op="save_bonus", value=4)]),
         needs=["turn_undead"]))
add("feat|Complete_Psionic|ELAN RESISTANCE, ENHANCED",
    dict(kind="reaction",
         rule=dict(time="pre_save", cost={"power_points": 1},
                   effects=[dict(op="save_bonus", value=6)]),
         needs=["power_points"],
         omits="the bonus also covering later saves until your next turn"))
add("feat|Complete_Scoundrel|Survivor’s Luck",
    dict(kind="reaction",
         rule=dict(time="save", cost={LUCK: 1}, effects=[dict(op="reroll")]),
         pools=pool(LUCK, 1, shared=True)))
for save, label in (("fort", "Fortitude"), ("will", "Will")):
    add(f"epic_feat|Epic Level Handbook|Dexterous {label}",
        dict(kind="reaction",
             rule=dict(time="pre_save", save_only=save, free=True,
                       cost={f"codex.dexterous_{save}": 1},
                       effects=[dict(op="substitute", value="$ref_save")]),
             params=["ref_save"], sample={"ref_save": 12},
             pools=pool(f"codex.dexterous_{save}", 1, ROUND),
             omits="the Reflex bonus is the sheet's total, fixed for the fight"))
for key in ("epic_feat|Epic Level Handbook|Epic Dodge", "feat|Complete_Adventurer|Epic Dodge"):
    add(key, dict(kind="reaction",
                  rule=dict(time="before", when="would_hit", free=True,
                            cost={"codex.epic_dodge": 1}, effects=[dict(op="cancel")]),
                  pools=pool("codex.epic_dodge", 1, ROUND), scope="duel",
                  omits="the attack still hits; the engine cancels it before damage"))


# ---------------------------------------------------------------- UA traits
# Unearthed Arcana character traits (UA ch. 1): each a small benefit and a
# drawback, read from the owner's UA scan (the Codex row has no full text; the
# scan is the private source repair, build.py records its sha256). Only traits
# whose benefit and drawback are plain skill, ability-check, save or AC
# modifiers (or an initiative modifier) are translated; a trait with a
# conditional or unexpressible half (speed, hit points per level, fear saves, grapple-only,
# simple-versus-complex checks, caster level) stays a gap rather than half a
# trait. Row names keep the export's OCR spelling ("Aqqressive", "Lasygoing").
UA = "feat|Unearthed_Arcana|"
KNOWLEDGE = ("arcana", "dungeoneering", "engineering", "geography", "history", "local",
             "nature", "nobility", "planes", "psionics", "religion")


def _skills_of(ability):
    from importlib import import_module
    for name in ("scripts.skill_check", "skill_check"):
        try:
            table = import_module(name).SKILL_ABILITY
            break
        except ImportError:
            continue
    return sorted(k for k, v in table.items() if v == ability)


def trait(name, *pairs, omits=None):
    extra = {"omits": omits} if omits else {}
    return modifier(name, *pairs, **extra)


for row, label, pairs, omits in (
    ("Abrasive", "Abrasive",
     [("skill.intimidate", 1), ("skill.diplomacy", -1), ("skill.bluff", -1)], None),
    ("Absent-Minded", "Absent-Minded",
     [(f"skill.knowledge_{k}", 1) for k in KNOWLEDGE] + [("skill.spot", -1), ("skill.listen", -1)],
     "the bonus does not let a Knowledge skill be used untrained"),
    ("Detached", "Detached", [("will", 1), ("ref", -1)], None),
    ("Dishonest", "Dishonest", [("skill.bluff", 1), ("skill.diplomacy", -2)],
     "available only with the Reputation variant"),
    ("Lasygoing", "Easygoing",
     [("skill.gather_information", 1), ("skill.intimidate", -1), ("skill.sense_motive", -1)], None),
    ("Farsighted", "Farsighted", [("skill.spot", 1), ("skill.search", -2)], None),
    ("Focused", "Focused", [("skill.concentration", 1), ("skill.spot", -1), ("skill.listen", -1)],
     None),
    ("Hardy", "Hardy", [("fort", 1), ("ref", -1)], None),
    ("Honest", "Honest", [("skill.diplomacy", 1), ("skill.bluff", -1), ("skill.sense_motive", -1)],
     None),
    ("Musclebound", "Musclebound",
     [(f"skill.{k}", 1) for k in _skills_of("str")] + [("check.str", 1)]
     + [(f"skill.{k}", -2) for k in _skills_of("dex")] + [("check.dex", -2)], None),
    ("Nearsighted", "Nearsighted", [("skill.search", 1), ("skill.spot", -1)], None),
    ("Passionate", "Passionate", [("fort", 1), ("will", -1)], None),
    ("Plucky", "Plucky", [("will", 1), ("fort", -1)], None),
    ("Polite", "Polite", [("skill.diplomacy", 1), ("skill.intimidate", -2)], None),
    ("Saddleborn", "Saddleborn", [("skill.ride", 1), ("skill.handle_animal", -1)], None),
    ("Suspicious", "Suspicious",
     [("skill.sense_motive", 1), ("skill.diplomacy", -1), ("skill.intimidate", -1)], None),
    ("Uncivilized", "Uncivilized",
     [("skill.handle_animal", 1), ("skill.bluff", -1), ("skill.diplomacy", -1),
      ("skill.gather_information", -1)], "the bonus on wild empathy checks (a class feature)"),
):
    add(UA + row, dict(trait(label, *pairs, omits=omits), heading=label))


# ---------------------------------------------------------------- hand gaps
# Rows read and judged not to convert, with the specific missing piece.
G = {
    UA + "Brawler": "needs primitive: unarmed-only attack and grapple modifier",
    UA + "Cautious": "needs primitive: AC bonus only while fighting defensively; fear-save penalty",
    UA + "Distinctive": "needs primitive: Reputation checks (UA variant)",
    UA + "Inattentive": "needs primitive: simple versus complex skill checks",
    UA + "Nightsighted": "needs primitive: darkvision range",
    UA + "Quick": "needs primitive: speed and hit points per level",
    UA + "Slow": "needs primitive: speed and hit points per level",
    UA + "Reckless": "needs primitive: melee-only attack and damage modifier",
    UA + "Relentless": "needs primitive: fatigue checks and exhaustion",
    UA + "Skinny": "needs primitive: check modifier against bull rush and overrun only",
    UA + "Slippery": "needs primitive: grapple-escape-only modifier",
    UA + "Stout": "needs primitive: check modifier against bull rush and overrun only",
    UA + "Specialized": "needs primitive: one chosen Craft, Knowledge or Profession skill",
    UA + "Speligifted": "needs primitive: caster level by school",
    "feat|Complete_Champion|EVIL DEVOTION": "needs primitive: allied aura (DR to allies) and DR bypass ruling",
    "feat|Complete_Champion|GOOD DEVOTION": "needs primitive: allied aura (DR to allies) and DR bypass ruling",
    "feat|Complete_Mage|FEY SKIN": "needs primitive: DR bypass (cold iron; owner ruling pending)",
    "feat|Complete_Mage|TOUGHENING TRANSMUTATION": "needs primitive: trigger on casting a spell",
    "feat|Complete_Warrior|GREATER RESILIENCY": "needs primitive: raise an existing DR (bypass stacking; owner ruling pending)",
    "feat|Dragon_Magic|DRACONIC ARMOR": "needs primitive: trigger on casting a spell",
    "feat|Expanded_Psionics_Handbook|MENTAL RESISTANCE": "needs primitive: DR against psionic attacks only",
    "feat|PHB2|TWO-WEAPON REND": "needs primitive: two-weapon fighting",
    "feat|PHB2|WATER SPLITTING STONE": "needs primitive: DR bypass (owner ruling pending)",
    "feat|SRD 3.5|Toughness": "needs primitive: hit point modifier",
    "epic_feat|Epic Level Handbook|Epic Toughness": "needs primitive: hit point modifier",
    "feat|Complete_Warrior|Epic Toughness": "needs primitive: hit point modifier",
    "feat|SRD 3.5|Mobility": "needs primitive: AC against attacks of opportunity only",
    "feat|SRD 3.5|Point Blank Shot": "engine built-in: profile point_blank flag",
    "feat|SRD 3.5|Precise Shot": "engine built-in: profile precise_shot flag",
    "feat|SRD 3.5|Blind-Fight": "engine built-in: audit_feats Blind-Fight",
    "feat|Complete_Warrior|IMPROVED COMBAT EXPERTISE":
        "needs primitive: Combat Expertise trade above 5",
    "feat|Complete_Warrior|Epic Combat Expertise":
        "needs primitive: Combat Expertise trade above 5",
    "feat|Complete_Champion|CHAOS DEVOTION": "needs primitive: bonus re-rolled each action",
    "feat|Complete_Champion|LUCK DEVOTION": "needs primitive: damage roll floor",
    "feat|Complete_Warrior|DIVINE VIGOR": "needs primitive: temporary hit points",
    "feat|Complete_Adventurer|RAZING STRIKE": "needs primitive: dice-valued damage on every hit",
    "feat|Complete_Scoundrel|Dumb Luck": "needs primitive: natural-1 trigger",
    "feat|Complete_Scoundrel|Better Lucky than Good": "needs primitive: natural-1 trigger",
    "feat|Complete_Scoundrel|Fortuitous Strike": "needs primitive: damage reroll",
    "feat|Complete_Scoundrel|Victor’s Luck": "needs primitive: confirmation reroll",
    "feat|Complete_Scoundrel|Advantageous Avoidance": "needs primitive: force an attack reroll",
    "feat|Complete_Champion|Resolute": "needs idiom: duration until the end of the next action",
    "feat|Tome_of_Battle|DEVOTED BULWARK": "needs primitive: melee-damage trigger",
    "feat|Expanded_Psionics_Handbook|PSIONIC DODGE": "needs primitive: psionic focus state",
    "feat|Complete_Psionic|STRENGTH OF TWO": "needs primitive: psionic focus state",
    "feat|Complete_Warrior|SPINNING HALBERD": "needs primitive: full-attack-only bonus and extra attack",
    "feat|Complete_Adventurer|COMBAT INTUITION": "needs primitive: bonus against a foe attacked last round",
    "feat|Complete_Divine|ELEPHANT’S HIDE": "needs primitive: natural armor replacement",
    "feat|Tome_of_Battle|RAPID ASSAULT": "needs primitive: dice-valued damage on every hit",
    "feat|Complete_Adventurer|DIVE FOR COVER": "needs primitive: reroll a failed Reflex save, then fall prone",
    "feat|PHB2|FIERY FIST": "needs primitive: energy damage on every hit",
    "feat|PHB2|FIERY KI DEFENSE": "needs primitive: damage to melee attackers",
    "epic_feat|Epic Level Handbook|Armor Skin": "covered elsewhere (D35E)",
    "epic_feat|Epic Level Handbook|Bulwark of Defense": "needs primitive: defensive stance state",
    "epic_feat|Epic Level Handbook|Self-Concealment": "needs primitive: miss chance only while Dex-denied",
    "epic_feat|Epic Level Handbook|Fast Healing": "needs primitive: fast healing",
    "epic_feat|Epic Level Handbook|Damage Reduction": "covered elsewhere (D35E)",
    "epic_feat|Epic Level Handbook|Energy Resistance": "needs primitive: energy resistance modifier",
    "epic_feat|Epic Level Handbook|Improved Spell Resistance": "needs primitive: spell resistance modifier",
}
for ability in ("Charisma", "Constitution", "Dexterity", "Intelligence", "Strength", "Wisdom"):
    G[f"epic_feat|Epic Level Handbook|Great {ability}"] = "needs primitive: ability score modifier"


# ---------------------------------------------------------------- spellcasting
# Spellcasting modifiers (abilities.SPELL_STATS): the save DC and the caster
# level check against spell resistance of the caster's tagged spell effects.
# "Caster level +N" also scales a spell's dice, range and duration, which a
# sheet sets when it compiles the spell (its "level" parameter); the engine
# stat covers the spell resistance check only, so those rows say so.
CL_OMIT = "caster level for other numbers: compile the spell at the raised level"
for key in ("feat|SRD 3.5|Spell Penetration", "feat|SRD 3.5|Greater Spell Penetration",
            "feat|Complete_Arcane|Epic Spell Penetration"):
    add(key, modifier(key.split("|")[2], ("spell_penetration", 2)))
add("feat|Complete_Psionic|Epic Power Penetration",
    modifier("Epic Power Penetration", ("spell_penetration.psionic", 2)))
add("feat|Complete_Mage|FEY POWER",
    modifier("Fey Power", ("spell_dc.enchantment", 1), ("spell_penetration.enchantment", 1),
             omits=CL_OMIT + "; warlock invocations"))
add("feat|Complete_Mage|FIENDISH POWER",
    modifier("Fiendish Power", ("spell_dc.evil", 1), ("spell_penetration.evil", 1),
             omits=CL_OMIT + "; warlock invocations"))
add("feat|Complete_Psionic|ILLITHID COMPULSION",
    modifier("Illithid Compulsion", ("spell_dc.compulsion", 1), ("spell_penetration.compulsion", 1),
             scope="condition: psionic powers only (a manifester's sheet)", omits=CL_OMIT))
# Spell Focus, Greater Spell Focus and Complete Arcane's Epic Spell Focus: +1
# each to the save DCs of the chosen school's spells; each stacks with the
# one before it ("spell_dc.<school>", untyped).
def school_focus(name, prerequisite=None):
    out = dict(kind="modifier",
               rule=dict(time="initial", effects=[dict(
                   op="mod", stat="$school_dc", value=1, group=f"codex.{_slug(name)}",
                   until="encounter")]),
               params=["school"], sample={"school": "evocation"})
    if prerequisite:
        out["omits"] = f"taken for a school that already has {prerequisite} (a sheet check)"
    return out


add("feat|SRD 3.5|Spell Focus", school_focus("Spell Focus"))
add("feat|SRD 3.5|Greater Spell Focus", school_focus("Greater Spell Focus", "Spell Focus"))
add("feat|Complete_Arcane|Epic Spell Focus", school_focus("Epic Spell Focus", "Greater Spell Focus"))
for key in ("feat|Complete_Arcane|DRACONIC POWER", "feat|Races_of_the_Dragon|DRACONIC POWER"):
    add(key, dict(kind="modifier",
                  rule=dict(time="initial", effects=[
                      dict(op="mod", stat="spell_penetration", value=1,
                           group="codex.draconic_power.spell_penetration", until="encounter"),
                      dict(op="mod", stat="$energy_dc", value=1,
                           group="codex.draconic_power.spell_dc", until="encounter")]),
                  params=["energy"], derive={}, sample={"energy": "fire"},
                  scope="condition: arcane spells (an arcane caster's sheet)",
                  omits=CL_OMIT + "; the heritage's subschool where it names one"))


# ---------------------------------------------------------------- metamagic
# A metamagic feat alters a spell as it is cast (scripts/metamagic.py): the
# entry records the alteration, the slot-level increase and any other cost.
# A sheet applies it with "metamagic": [<feat>] on a spell entry.
def meta(op, slots, cost=None, params=None, sample=None, pools=None, omits=None, **fixed):
    out = dict(kind="metamagic", metamagic=dict(op=op, slots=slots, cost=cost or {}, **fixed))
    if params:
        out.update(params=params, sample=sample)
    if pools:
        out["pools"] = pools
    if omits:
        out["omits"] = omits
    return out


SRD_META = {"Empower Spell": ("empower", 2), "Enlarge Spell": ("enlarge", 1),
            "Quicken Spell": ("quicken", 4),
            "Extend Spell": ("extend", 1), "Maximize Spell": ("maximize", 3),
            "Silent Spell": ("silent", 1), "Widen Spell": ("widen", 3)}
for name, (op, slots) in SRD_META.items():
    add(f"feat|SRD 3.5|{name}", meta(op, slots))
add("feat|SRD 3.5|Heighten Spell", meta("heighten", 0, params=["to"], sample={"to": 9}))
for name, op in (("EMPOWER", "empower"), ("EXTEND", "extend"), ("MAXIMIZE", "maximize"),
                 ("QUICKEN", "quicken"), ("SILENT", "silent"), ("WIDEN", "widen")):
    slug = f"codex.sudden_{op}"
    add(f"feat|Complete_Arcane|SUDDEN {name}",
        meta(op, 0, cost={slug: 1}, pools=pool(slug),
             omits="using the feat on a spell that already carries the full metamagic feat"))
add("feat|Complete_Arcane|ENERGY SUBSTITUTION",
    meta("energy", 0, params=["energy"], sample={"energy": "cold"}, choices=["acid", "cold",
                                                                          "electricity", "fire"]))
# Metapsionic feats: expend psionic focus (pool "psionic_focus", regained by
# the Psionic Focus rule: a full-round DC 20 Concentration check) and pay
# extra power points. Power Penetration and Psionic Endowment are alterations
# of one manifestation too.
FOCUS = "psionic_focus"
for name, op, points in (("ENLARGE POWER", "enlarge", 0), ("EXTEND POWER", "extend", 2),
                         ("MAXIMIZE POWER", "maximize", 4), ("MPOWER POWER", "empower", 2),
                         ("QUICKEN POWER", "quicken", 6), ("WIDEN POWER", "widen", 4)):
    cost = {FOCUS: 1, **({"pp": points} if points else {})}
    add(f"feat|Expanded_Psionics_Handbook|{name}", meta(op, 0, cost=cost))
add("feat|Expanded_Psionics_Handbook|PSIONIC ENDOWMENT", meta("dc", 0, cost={FOCUS: 1}, value=1))
add("feat|Expanded_Psionics_Handbook|GREATER PSIONIC ENDOWMENT",
    meta("dc", 0, cost={FOCUS: 1}, value=2,
         omits="used in place of Psionic Endowment, whose prerequisite it is"))
add("feat|Expanded_Psionics_Handbook|POWER PENETRATION",
    meta("penetration", 0, cost={FOCUS: 1}, value=4))
add("feat|Expanded_Psionics_Handbook|GREATER POWER PENETRATION",
    # Its +4 stacks with Power Penetration's +4 (its prerequisite): one
    # alteration of +8, as an alteration applies once.
    meta("penetration", 0, cost={FOCUS: 1}, value=8))

G.update({
    "feat|SRD 3.5|Still Spell": "needs primitive: somatic components (casting while bound or grappled)",
    "feat|Complete_Arcane|SUDDEN STILL": "needs primitive: somatic components (casting while bound or grappled)",
    "feat|Complete_Arcane|TWIN SPELL": "needs primitive: one roll applied to both instances of a spell",
    "feat|Expanded_Psionics_Handbook|TWIN POWER": "needs primitive: one roll applied to both instances of a power",
})


# ---------------------------------------------------------------- skills
# Skill modifiers (abilities "skill.<name>", PR #245): the turn reads them
# where it rolls the skill (Concentration, Tumble, Listen, Move Silently ...);
# the others are carried for checks the engine does not roll yet.
def skills(name, value, *names, bonus=None, **extra):
    effects = []
    for skill in names:
        e = dict(op="mod", stat="skill." + skill, value=value,
                 group=f"codex.{_slug(name)}.{skill}", until="encounter")
        if bonus:
            e["bonus"] = bonus
        effects.append(e)
    return dict(kind="modifier", rule=dict(time="initial", effects=effects), **extra)


for name, pair in {
    "Agile": ("balance", "escape_artist"), "Alertness": ("listen", "spot"),
    "Deceitful": ("disguise", "forgery"), "Deft Hands": ("sleight_of_hand", "use_rope"),
    "Diligent": ("appraise", "decipher_script"), "Investigator": ("gather_information", "search"),
    "Magical Aptitude": ("spellcraft", "use_magic_device"), "Negotiator": ("diplomacy", "sense_motive"),
    "Nimble Fingers": ("disable_device", "open_lock"), "Persuasive": ("bluff", "intimidate"),
    "Self-Sufficient": ("heal", "survival"),
}.items():
    add(f"feat|SRD 3.5|{name}", skills(name, 2, *pair))
add("feat|Expanded_Psionics_Handbook|AUTONOMOUS",
    skills("Autonomous", 2, "autohypnosis", "knowledge_psionics"))
add("feat|Expanded_Psionics_Handbook|PSIONIC AFFINITY",
    skills("Psionic Affinity", 2, "psicraft", "use_psionic_device"))
add("feat|Complete_Adventurer|Epic Reputation",
    skills("Epic Reputation", 4, "bluff", "diplomacy", "gather_information", "intimidate", "perform"))
add("feat|Dragon_Magic|INITIATE OF LENDYS",
    skills("Initiate of Lendys", 1, "gather_information", "sense_motive", bonus="competence",
           omits="the class skills it adds (a sheet total); the spells it adds to the cleric list"))


def chosen_skill(name, value):
    return dict(kind="modifier",
                rule=dict(time="initial", effects=[dict(
                    op="mod", stat="$skill_stat", value=value, group=f"codex.{_slug(name)}",
                    until="encounter")]),
                params=["skill"], sample={"skill": "concentration"})


add("feat|SRD 3.5|Skill Focus", chosen_skill("Skill Focus", 3))
add("feat|Complete_Adventurer|Epic Skill Focus", chosen_skill("Epic Skill Focus", 10))
add("epic_feat|Epic Level Handbook|Epic Skill Focus", chosen_skill("Epic Skill Focus", 10))
KNOWLEDGE = ("knowledge_arcana", "knowledge_dungeoneering", "knowledge_engineering",
             "knowledge_geography", "knowledge_history", "knowledge_local", "knowledge_nature",
             "knowledge_nobility", "knowledge_planes", "knowledge_psionics", "knowledge_religion")
add("feat|Dragon_Magic|DRACONIC KNOWLEDGE",
    dict(kind="modifier",
         rule=dict(time="initial", effects=[
             dict(op="mod", stat="skill." + k, value="$draconic_feats",
                  group=f"codex.draconic_knowledge.{k}", until="encounter") for k in KNOWLEDGE]),
         params=["draconic_feats"], sample={"draconic_feats": 2},
         omits="Knowledge as a class skill (a sheet total)"))


# ---------------------------------------------------------------- initiative
# "initiative" modifiers are read once, when the encounter rolls initiative.
add("feat|SRD 3.5|Improved Initiative", modifier("Improved Initiative", ("initiative", 4)))
add("epic_feat|Epic Level Handbook|Superior Initiative",
    modifier("Superior Initiative", ("initiative", 8),
             omits="it does not stack with Improved Initiative: opt in one of the two"))
add("feat|Complete_Adventurer|QUICK RECONNOITER",
    modifier("Quick Reconnoiter", ("initiative", 2),
             omits="one Spot and one Listen check each round as a free action"))


# ---------------------------------------------------------------- corpus pass 1
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 1).
def _competence_skill(name, value, **extra):
    out = chosen_skill(name, value)
    out["rule"]["effects"][0]["bonus"] = "competence"
    out.update(extra)
    return out


add("feat|Complete_Psionic|FAVORED IN GUILD",
    _competence_skill("Favored in Guild", 2,
                      omits="the skill must be one of the guild's associated skills; "
                            "the guild's fringe benefit"))
add("feat|Complete_Arcane|Precocious Apprentice",
    skills("Precocious Apprentice", 2, "spellcraft",
           omits="the extra 2nd-level spell slot and its DC 8 caster level check"))
add("feat|PHB2|GRENADIER",
    weapon("Grenadier", ("accuracy", 1), ("bonus", 1),
           omits="the weapon must be a splash weapon; the bonus on its splash damage"))
# The row title is OCR damage: the text is PHB2's Melee Weapon Mastery.
add("feat|PHB2|Focus with selected weapon, Weapon Special",
    weapon("Melee Weapon Mastery", ("accuracy", 2), ("bonus", 2),
           omits="every melee weapon of the chosen damage type, not one weapon"))
_esf = school_focus("Epic Spell Focus")
_esf["rule"]["effects"][0]["value"] = 6
_esf["omits"] = "overlaps Spell Focus and Greater Spell Focus: opt in this one alone"
add("epic_feat|Epic Level Handbook|Epic Spell Focus", _esf)

NO_FIGHT = "source: no combat effect ({})"
_ITEM = NO_FIGHT.format("item creation")
G.update({k: _ITEM for k in (
    "epic_feat|Epic Level Handbook|Craft Epic Magic Arms and Armor",
    "epic_feat|Epic Level Handbook|Craft Epic Rod",
    "epic_feat|Epic Level Handbook|Craft Epic Staff",
    "epic_feat|Epic Level Handbook|Craft Epic Wondrous Item",
    "epic_feat|Epic Level Handbook|Efficient Item Creation",
    "epic_feat|Epic Level Handbook|Forge Epic Ring",
    "epic_feat|Epic Level Handbook|Scribe Epic Scroll",
    "feat|SRD 3.5|Brew Potion",
    "feat|Expanded_Psionics_Handbook|CRAFT COGNIZANCE CRYSTAL",
    "feat|Complete_Arcane|CRAFT CONTINGENT SPELL",
    "feat|Expanded_Psionics_Handbook|CRAFT DORJE",
    "feat|Expanded_Psionics_Handbook|CRAFT PSICROWN",
    "feat|Expanded_Psionics_Handbook|CRAFT PSIONIC ARMS AND ARMOR",
    "feat|SRD 3.5|Craft Magic Arms And Armor",
    "feat|SRD 3.5|Craft Rod",
    "feat|SRD 3.5|Craft Staff",
    "feat|SRD 3.5|Craft Wand",
    "feat|SRD 3.5|Craft Wondrous Item",
    "feat|SRD 3.5|Forge Ring",
    "feat|Expanded_Psionics_Handbook|IMPRINT STONE",
    "feat|Complete_Divine|SANCTIFY RELIC",
    "feat|Expanded_Psionics_Handbook|SCRIBE TATTOO",
    "feat|SRD 3.5|Scribe Scroll",
    "feat|Unearthed_Arcana|Talented Crafter",
    "feat|Races_of_the_Dragon|WYRMGRAFTER",
)})
G.update({
    "epic_feat|Epic Level Handbook|Polyglot": NO_FIGHT.format("languages"),
    "feat|Complete_Adventurer|Polyglot": NO_FIGHT.format("languages"),
    "feat|Complete_Arcane|COMMUNICATOR": NO_FIGHT.format("arcane mark, comprehend languages, message"),
    "feat|Complete_Adventurer|Character": NO_FIGHT.format("organization membership text, not a feat"),
    "feat|Complete_Scoundrel|Chant of the Long Road": NO_FIGHT.format("overland march pace"),
    "feat|Complete_Scoundrel|Listen to This": NO_FIGHT.format("repeating overheard sounds"),
    "feat|Complete_Scoundrel|Magical Appraisal": NO_FIGHT.format("identifying magic items"),
    "feat|Tome_of_Magic|TRUENAME RESEARCH": NO_FIGHT.format("truename research"),
    "feat|Tome_of_Magic|RECITATION OF MINDFUL STATE": NO_FIGHT.format("bonus on one craft-type skill check"),
    "feat|Tome_of_Magic|RECITATION OF VITAL STATE": NO_FIGHT.format("cures disease"),
    "epic_feat|Epic Level Handbook|Extended Life Span": NO_FIGHT.format("age categories"),
    "feat|Complete_Adventurer|Extra Tricks": NO_FIGHT.format("animal tricks learned"),
    # Rows that need an engine piece.
    "feat|Complete_Champion|Alternative Class Feature Name": "source: alternative class feature section (barbarian totems), not a feat",
    "feat|Complete_Champion|Totem Manifestation": "source: alternative class feature (barbarian), not a feat",
    "feat|Tome_of_Magic|BIND VESTIGE": "needs primitive: binder vestige pact",
    "feat|PHB2|COUNTERATTACK": "needs primitive: immediate-action melee attack when attacked (fighter ACF)",
    "feat|Races_of_the_Dragon|DRACONIC TOUGHNESS": "needs primitive: hit point modifier",
    "feat|Complete_Psionic|FAVORED IN GUILD": None,
    "feat|Complete_Arcane|Illus. by D. Crabapple": "needs primitive: extra negative-energy dice on necromancy spells (row title is a caption)",
    "feat|Complete_Champion|KNOWLEDGE DEVOTION": "needs primitive: attack and damage bonus from a Knowledge check table",
    "feat|PHB2|MAD ALCHEMIST": "needs primitive: tactical-feat trigger sequence",
    "feat|Complete_Scoundrel|Master Spellthief": "needs primitive: caster level stacking and arcane spell failure (sheet totals)",
    "feat|Complete_Divine|OLVERINE’S RAGE": "needs primitive: ability score modifier (rage spending wild shape after damage)",
    "feat|Complete_Psionic|PSIONIC MASTERY": "needs primitive: take 10 on manifester level checks",
    "feat|Complete_Psionic|PSYMBIOT": "needs primitive: psionic focus state and psionic ally within 10 feet",
    "feat|Complete_Scoundrel|Poison Expert": "needs primitive: save DC of poisons the holder applies",
    "feat|Complete_Scoundrel|Poison Master": "needs primitive: damage of poisons the holder applies",
    "feat|PHB2|RITUAL BLOOD BONDS": "needs primitive: save bonus against fear only (ritual on allies)",
    "feat|PHB2|SACKED RADIANCE": "needs primitive: aura of save bonuses against fear, poison, disease and death",
    "feat|Complete_Adventurer|SCENT": "needs primitive: wild shape uses spent for scent",
    "feat|Complete_Scoundrel|Savvy Rogue": "needs primitive: rogue special ability upgrades (defensive roll, opportunist)",
    "feat|Complete_Warrior|THREE MOUNTAINS": "needs primitive: trigger on the second hit on one foe in a round",
    "feat|PHB2|TROPHY COLLECTOR": "needs primitive: skill modifier against one creature type",
    "feat|Complete_Arcane|WANDSTRIKE": "needs primitive: wand charge spent in a melee touch attack",
    "feat|Races_of_the_Dragon|WING EXPERT": "needs primitive: tactical-feat trigger sequence",
    "feat|Races_of_the_Wild|WINGED WARRIOR": "needs primitive: tactical-feat trigger sequence",
    "feat|Dragon_Magic|WORDS OF DRACONIC POWER": "needs primitive: ceremony buffs on allies (language-dependent spells)",
    "feat|Expanded_Psionics_Handbook|WOUNDING ATTACK": "needs primitive: psionic focus state; Con damage on hit",
    "epic_feat|Epic Level Handbook|Improved Death Attack": "needs primitive: death attack class feature",
    "epic_feat|Epic Level Handbook|Permanent Emanation": "needs primitive: permanent personal emanation spell",
    "epic_feat|Epic Level Handbook|Spectral Strike": "needs primitive: incorporeal 50% damage miss chance",
    "feat|Complete_Divine|Spectral Strike": "needs primitive: incorporeal 50% damage miss chance",
    "epic_feat|Epic Level Handbook|Vorpal Strike": "needs primitive: vorpal weapon quality",
    "feat|Complete_Scoundrel|Back on Your Feet": "needs primitive: stand from prone as an immediate action",
    "feat|Complete_Adventurer|Bh FIGHTING": "needs primitive: two-weapon fighting",
    "feat|PHB2|DEADEYE SHOT": "needs primitive: readied ranged attack when an ally hits",
    "feat|Complete_Scoundrel|Daring Warrior": "needs primitive: class levels stacking for grace and dodge bonus (sheet totals)",
    "feat|Complete_Psionic|ECTOPIC FORM": "needs primitive: astral construct ectopic forms",
    "feat|Complete_Psionic|Ectopic Form (Emerald Gyre)": "needs primitive: astral construct ectopic forms (improved grab)",
    "feat|Complete_Psionic|Ectopic Form (Iridescent Serpent)": "needs primitive: astral construct ectopic forms (energy resistance)",
    "feat|Complete_Psionic|ELAN RESILIENCE, ENHANCED": "needs primitive: power points spent to reduce incoming damage",
    "feat|Complete_Psionic|ELEMENTAL ENVOY": "needs primitive: companion or summoned creature (psicrystal envoy)",
    "feat|Complete_Divine|ELEMENTAL HEALING": "needs primitive: area healing of creatures of one elemental subtype",
    "feat|Complete_Adventurer|EXPERT TACTICIAN": "needs primitive: attack of opportunity trigger",
    "feat|Complete_Warrior|FLICK OF THE WRIST": "needs primitive: foe flat-footed on the attack after a quick draw",
    "feat|Races_of_the_Wild|OPTIONS": "needs primitive: foe flat-footed on the attack after a quick draw",
    "feat|Expanded_Psionics_Handbook|FOCUSED SUNDER": "needs primitive: psionic focus state; sunder and object hardness",
    "feat|Complete_Scoundrel|False Theurgy": "needs primitive: spell identification and counterspelling",
    "feat|Complete_Psionic|GREATER": "needs primitive: powers known (sheet total)",
    "feat|PHB2|HINDERING OPPORTUNIST": "needs primitive: attack of opportunity trigger; aid another",
    "feat|Complete_Warrior|IMPROVED BUCKLER DEFENSE": "needs primitive: two-weapon fighting (buckler AC kept)",
    "feat|SRD 3.5|Improved Counterspell": "needs primitive: counterspelling",
    "feat|Complete_Warrior|LIGHTNING MACE": "needs primitive: extra attack on a threat roll (two light maces)",
    "feat|Complete_Psionic|LURK MASTER": "needs primitive: lurk augment class feature",
    "feat|Complete_Psionic|MIND EMPOWERMENT": "needs primitive: psychic strike damage stored after dropping a foe",
    "feat|PHB2|OVERWHELMING ASSAULT": "needs primitive: bonus when a designated adjacent foe did not attack you",
    "feat|Complete_Arcane|PIERCE MAGICAL CONCEALMENT": "needs primitive: ignore magical concealment only; caster level -4",
    "feat|Complete_Arcane|PIERCE MAGICAL PROTECTION": "needs primitive: attack ignoring spell AC bonuses, dispelling them",
    "feat|Complete_Divine|PROFANE BOOST": "needs primitive: aura maximizing inflict spells cast on creatures in it",
    "feat|Complete_Divine|SACRED BOOST": "needs primitive: aura maximizing cure spells cast on creatures in it",
    "feat|Complete_Divine|SACRED HEALING": "needs primitive: fast healing (area grant)",
    "feat|PHB2|RAPID BLITZ": "needs primitive: Spring Attack against several targets",
    "feat|Complete_Warrior|SHARP-SHOOTING": "needs primitive: cover AC modifier",
    "feat|PHB2|SHORT HAFT": "needs primitive: reach weapons threatening adjacent squares",
})
del G["feat|Complete_Psionic|FAVORED IN GUILD"]


# ---------------------------------------------------------------- corpus pass 2
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 2).
#
# REPAIR: rows whose own text is OCR-damaged ("44 bones" for "+4 bonus"). The
# numbers were read against the same feat in a second scan of the book; build
# --repair stores that section privately and the table keeps its hash.
ELH_SCAN = "_text/D&D 3.5e/DM Toolkits/Epic Level Handbook.md"
REPAIR = {
    "epic_feat|Epic Level Handbook|Epic Reputation":
        dict(scan=ELH_SCAN, heading="Epic Reputation [Epic]", lines=5),
    "epic_feat|Epic Level Handbook|Epic Spell Penetration":
        dict(scan=ELH_SCAN, heading="Epic Spell Penetration [Epic]", lines=23),
}
add("epic_feat|Epic Level Handbook|Epic Reputation",
    skills("Epic Reputation", 4, "bluff", "diplomacy", "gather_information", "intimidate", "perform"))
add("epic_feat|Epic Level Handbook|Epic Spell Penetration",
    modifier("Epic Spell Penetration", ("spell_penetration", 6),
             omits="overlaps Spell Penetration and Greater Spell Penetration: opt in this one alone"))
_sc = modifier("Supernatural Crusader", ("accuracy", 1), ("bonus", 1),
               scope="condition: the foe has a supernatural special ability",
               omits="weapon damage only, not spell or other damage")
for _e in _sc["rule"]["effects"]:
    _e["bonus"] = "insight"
add("feat|Tome_of_Magic|SUPERNATURAL CRUSADER", _sc)
add("feat|Complete_Champion|BATTLE BLESSING",
    meta("quicken", 0, omits="paladin spells only; a standard-action spell becomes swift, "
                             "a full-round spell becomes standard (not swift)"))

_PHB2_FOCUS = "needs primitive: combat focus state (PHB2 combat form feats)"
_DR = "needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling)"
_BARD = "needs primitive: bardic music"
_WILD = "needs primitive: wild shape"
_DEFLECT = "needs primitive: Deflect Arrows (deflecting ranged attacks)"
G.update({
    # Proficiency feats: the -4 non-proficient penalty is a sheet attack total.
    "feat|SRD 3.5|Tower Shield Proficiency": "engine built-in: proficiency is a sheet total",
    "feat|Unearthed_Arcana|Weapon Group (Exotic Double Weapons)":
        "engine built-in: proficiency is a sheet total",
    "feat|Complete_Psionic|TWO-BLADED MIND BLADE": "needs primitive: mind blade shapes (soulknife)",
    "feat|Tome_of_Magic|SUPERNATURAL":
        "needs primitive: save bonus against a descriptor (supernatural special attacks)",
    "feat|Tome_of_Battle|The blood of":
        "needs primitive: unarmed damage die by character level (row spans two feats)",
    "feat|PHB2|UNGING STRIKE": "needs primitive: weapon reach and positioning",
    "feat|PHB2|VERSATILE UNARMED STRIKE": "needs primitive: chosen damage type (DR ruling pending)",
    "feat|Tome_of_Battle|VITAL REGOVERY": "needs primitive: martial maneuver recovery",
    "feat|PHB2|When you maint": _PHB2_FOCUS + "; fast healing",
    "feat|Complete_Warrior|Wield Oversized Weapon": "needs primitive: weapon size category",
    "epic_feat|Epic Level Handbook|Bonus Domain":
        "source: no combat effect (domain spell list access; text damaged)",
    "feat|Complete_Divine|Bonus Domain": "source: no combat effect (domain spell list access)",
    "epic_feat|Epic Level Handbook|Great Smiting": "needs primitive: smite modifier",
    "epic_feat|Epic Level Handbook|Improved Aura of Despair":
        "needs primitive: aura of despair class feature (save penalty to foes)",
    "epic_feat|Epic Level Handbook|Improved Manifestation":
        "needs primitive: metapsionic power point cost cap (text damaged)",
    "feat|Expanded_Psionics_Handbook|Improved Manifestation":
        "needs primitive: power point reserve increase (sheet total)",
    "epic_feat|Epic Level Handbook|Lingering Damage": "needs primitive: precision damage modifier",
    "epic_feat|Epic Level Handbook|Swarm of Arrows":
        "needs primitive: one ranged attack against every foe in range",
    "epic_feat|Epic Level Handbook|Tenacious Magic": "needs primitive: dispelling and suppression",
    "epic_feat|Epic Level Handbook|Thundering Rage": "needs primitive: rage state; thundering weapon",
    "epic_feat|Epic Level Handbook|Zone of Animation":
        "needs primitive: turn or rebuke undead (animating corpses)",
    "feat|PHB2|COMBAT DEFENSE": _PHB2_FOCUS,
    "feat|PHB2|COMBAT STRIKE": _PHB2_FOCUS,
    "feat|Complete_Arcane|DRACONIC CLAW":
        "needs primitive: natural weapon grant; swift-action attack after casting",
    "feat|Complete_Arcane|DRACONIC RESISTANCE":
        "needs primitive: energy resistance modifier (scales with draconic feats)",
    "feat|Races_of_the_Dragon|DRACONIC RESISTANCE":
        "needs primitive: energy resistance modifier (scales with draconic feats)",
    "feat|Dragon_Magic|DRACONIC VIGOR": "needs primitive: healing triggered by casting a spell",
    "feat|Races_of_the_Dragon|DRAGON TAIL": "needs primitive: natural weapon grant (tail slap)",
    "feat|Dragon_Magic|DRAGONFIRE ASSAULT":
        "needs primitive: Power Attack damage dealt as an energy type",
    "feat|Expanded_Psionics_Handbook|GREATER PSIONIC FIST": "needs primitive: psionic focus state",
    "feat|Expanded_Psionics_Handbook|GREATER PSIONIC WEAPON": "needs primitive: psionic focus state",
    "feat|SRD 3.5|Great Cleave": "needs primitive: cleave (extra attack after dropping a foe)",
    "feat|Complete_Adventurer|Improved Skirmish":
        "needs primitive: precision damage modifier (skirmish; text truncated)",
    "feat|Complete_Warrior|QUICK STAFF":
        "needs primitive: Combat Expertise dodge bonus raised by 2 (quarterstaff)",
    # Epic Level Handbook: the export's OCR is damaged; verdicts read what survives.
    "epic_feat|Epic Level Handbook|Augmented Alchemy": NO_FIGHT.format("item creation"),
    "epic_feat|Epic Level Handbook|Automatic Quicken Spell":
        "needs primitive: metamagic applied automatically to low-level spells",
    "epic_feat|Epic Level Handbook|Automatic Silent Spell":
        "needs primitive: metamagic applied automatically to low-level spells",
    "epic_feat|Epic Level Handbook|Automatic Still Spell":
        "needs primitive: metamagic applied automatically to low-level spells",
    "epic_feat|Epic Level Handbook|Bane of Enemies": _DR + "; favored enemies only",
    "epic_feat|Epic Level Handbook|Beast Companion": "needs primitive: companion or summoned creature",
    "epic_feat|Epic Level Handbook|Beast Wild Shape": _WILD,
    "epic_feat|Epic Level Handbook|Blinding Speed":
        "needs primitive: self haste for rounds per day (text damaged)",
    "epic_feat|Epic Level Handbook|Bulwark of Defense":
        "needs primitive: defensive stance class feature",
    "epic_feat|Epic Level Handbook|Combat Archery":
        "needs primitive: attack of opportunity trigger (ranged attacks provoking)",
    "epic_feat|Epic Level Handbook|Deafening Song": _BARD,
    "epic_feat|Epic Level Handbook|Death of Enemies":
        "needs primitive: favored-enemy condition; critical-hit save-or-die rider",
    "epic_feat|Epic Level Handbook|Devastating Critical":
        "needs primitive: critical-hit save-or-die rider",
    "epic_feat|Epic Level Handbook|Diminutive Wild Shape": _WILD,
    "epic_feat|Epic Level Handbook|Dire Charge": "needs primitive: charge",
    "epic_feat|Epic Level Handbook|Distant Shot": "needs primitive: range increments",
    "epic_feat|Epic Level Handbook|Dragon Wild Shape": _WILD,
    "epic_feat|Epic Level Handbook|Energy Resistance": "needs primitive: energy resistance modifier",
    "epic_feat|Epic Level Handbook|Enhance Spell":
        "needs primitive: metamagic raising a spell's damage-dice cap",
    "epic_feat|Epic Level Handbook|Epic Endurance":
        NO_FIGHT.format("checks for prolonged exertion: running, swimming, held breath"),
    "epic_feat|Epic Level Handbook|Epic Inspiration": _BARD,
    "epic_feat|Epic Level Handbook|Epic Leadership": NO_FIGHT.format("cohort and followers"),
    "epic_feat|Epic Level Handbook|Epic Speed": "needs primitive: movement speed modifier",
    "epic_feat|Epic Level Handbook|Epic Spellcasting": "needs primitive: epic spellcasting",
    "epic_feat|Epic Level Handbook|Epic Toughness": "needs primitive: hit point modifier",
    "epic_feat|Epic Level Handbook|Exceptional Deflection": _DEFLECT,
    "epic_feat|Epic Level Handbook|Familiar Spell":
        "needs primitive: companion or summoned creature (familiar)",
    "epic_feat|Epic Level Handbook|Fast Healing": "needs primitive: fast healing",
    "epic_feat|Epic Level Handbook|Gargantuan Wild Shape": _WILD,
    "epic_feat|Epic Level Handbook|Group Inspiration": _BARD,
    "epic_feat|Epic Level Handbook|Hindering Song": _BARD,
    "epic_feat|Epic Level Handbook|Holy Strike": _DR,
    "epic_feat|Epic Level Handbook|Ignore Material Components":
        "needs primitive: material components",
    "epic_feat|Epic Level Handbook|Improved Alignment-Based Casting":
        "needs primitive: caster level modifier (alignment descriptor)",
    "epic_feat|Epic Level Handbook|Improved Arrow of Death":
        "needs primitive: arrow of death class feature",
    "epic_feat|Epic Level Handbook|Improved Combat Casting":
        "needs primitive: attack of opportunity trigger (casting while threatened)",
    "epic_feat|Epic Level Handbook|Improved Combat Reflexes":
        "needs primitive: attack of opportunity trigger",
    "epic_feat|Epic Level Handbook|Improved Elemental Wild Shape": _WILD,
    "epic_feat|Epic Level Handbook|Improved Favored Enemy": "needs primitive: favored-enemy condition",
    "epic_feat|Epic Level Handbook|Improved Heighten Spell":
        "needs primitive: heighten above 9th level",
    "epic_feat|Epic Level Handbook|Improved Ki Strike":
        "needs primitive: DR bypass by enhancement (owner ruling pending)",
    "epic_feat|Epic Level Handbook|Improved Manyshot":
        "needs primitive: Manyshot (several arrows in one attack)",
    "epic_feat|Epic Level Handbook|Improved Metamagic":
        "needs primitive: metamagic slot cost reduction",
    "epic_feat|Epic Level Handbook|Improved Sneak Attack": "needs primitive: precision damage modifier",
    "epic_feat|Epic Level Handbook|Infinite Deflection": _DEFLECT,
    "epic_feat|Epic Level Handbook|Inspire Excellence": _BARD,
    "epic_feat|Epic Level Handbook|Instant Reload": "needs primitive: crossbow reload actions",
    "epic_feat|Epic Level Handbook|Intensify Spell":
        "needs primitive: metamagic doubling maximized effects",
    "epic_feat|Epic Level Handbook|Keen Strike":
        "needs primitive: critical threat range modifier (keen unarmed strike)",
    "epic_feat|Epic Level Handbook|Lasting Inspiration": _BARD,
    "epic_feat|Epic Level Handbook|Legendary Climber": NO_FIGHT.format("climbing"),
    "epic_feat|Epic Level Handbook|Legendary Commander": NO_FIGHT.format("followers"),
    "epic_feat|Epic Level Handbook|Legendary Leaper": NO_FIGHT.format("jumping"),
    "epic_feat|Epic Level Handbook|Legendary Rider": "needs primitive: mounted combat",
    "epic_feat|Epic Level Handbook|Legendary Tracker": NO_FIGHT.format("tracking"),
    "epic_feat|Epic Level Handbook|Legendary Wrestler":
        "needs primitive: grapple check modifier",
    "epic_feat|Epic Level Handbook|Master Staff":
        "needs primitive: item charges paid with spell slots",
    "epic_feat|Epic Level Handbook|Master Wand":
        "needs primitive: item charges paid with spell slots",
    "epic_feat|Epic Level Handbook|Mighty Rage": "needs primitive: rage state",
    "epic_feat|Epic Level Handbook|Mobile Defense":
        "needs primitive: defensive stance class feature",
    "epic_feat|Epic Level Handbook|Multispell":
        "needs primitive: extra quickened spell per round",
    "epic_feat|Epic Level Handbook|Multiweapon Rend": "needs primitive: two-weapon fighting (rend)",
    "epic_feat|Epic Level Handbook|Music of the Gods": _BARD,
    "epic_feat|Epic Level Handbook|Negative Energy Burst":
        "needs primitive: turn or rebuke undead (negative level burst)",
    "epic_feat|Epic Level Handbook|Overwhelming Critical":
        "needs primitive: critical-hit bonus damage by multiplier",
    "epic_feat|Epic Level Handbook|Penetrate Damage Reduction":
        "needs primitive: DR bypass by enhancement (owner ruling pending)",
    "epic_feat|Epic Level Handbook|Perfect Health":
        "needs primitive: immunity to nonmagical disease and weak poisons",
    "epic_feat|Epic Level Handbook|Perfect Multiweapon Fighting":
        "needs primitive: two-weapon fighting",
    "epic_feat|Epic Level Handbook|Perfect Two-Weapon Fighting":
        "needs primitive: two-weapon fighting",
    "epic_feat|Epic Level Handbook|Planar Turning":
        "needs primitive: turn or rebuke undead (outsiders)",
    "epic_feat|Epic Level Handbook|Plant Wild Shape": _WILD,
    "epic_feat|Epic Level Handbook|Positive Energy Aura":
        "needs primitive: turn or rebuke undead (automatic aura)",
    "epic_feat|Epic Level Handbook|Ranged Inspiration": _BARD,
    "epic_feat|Epic Level Handbook|Rapid Inspiration": _BARD,
    "epic_feat|Epic Level Handbook|Reactive Countersong": _BARD,
    "epic_feat|Epic Level Handbook|Reflect Arrows": _DEFLECT,
    "epic_feat|Epic Level Handbook|Righteous Strike": _DR,
})


# ---------------------------------------------------------------- corpus pass 3
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 3).
_sconc = modifier("Self-Concealment", ("concealment", "$miss_chance"), params=["times_taken"],
                  derive={"miss_chance": "min(50, 10 * times_taken)"},
                  sample={"times_taken": 1},
                  omits="lost whenever the holder would lose its Dexterity bonus to AC")
add("epic_feat|Epic Level Handbook|Self-Concealment", _sconc)
add("feat|Races_of_the_Wild|AERIAL REFLEXES",
    dict(modifier("Aerial Reflexes", ("ref", "$maneuverability_bonus")),
         params=["maneuverability_bonus"], sample={"maneuverability_bonus": 2},
         scope="condition: flying (clumsy +0, poor +1, average +2, good +3, perfect +4)",
         omits="the bonus applies only while airborne"))
add("feat|PHB2|ARMOR SPECIALIZATION",
    modifier("Armor Specialization", ("dr", 2),
             scope="condition: masterwork medium or heavy armor of the chosen type",
             omits="lost whenever the holder loses its Dexterity bonus to AC"))
add("feat|Complete_Arcane|Automatic Silent Spell",
    meta("silent", 0, omits="0- to 3rd-level spells only, three more levels each time taken: "
                            "a sheet names it on those spells"))
add(UA + "Aqqressive", dict(trait("Aggressive", ("initiative", 2), ("ac", -1)),
                            heading="Aqqressive"))

_RESERVE = "needs primitive: reserve feat (highest spell available)"
G.update({
    # A spell slot spent (standard action) for flight at twice land speed for
    # rounds equal to the slot level: the "flight" mod expresses it, but the
    # tactics never pick a main-action self buff, so the rule would never run.
    "feat|PHB2|CELESTIAL SORCERER WINGS":
        "needs primitive: tactics choosing a standard-action self buff (flight)",
    "epic_feat|Epic Level Handbook|Ruinous Rage": "needs primitive: rage state (ignoring object hardness)",
    "epic_feat|Epic Level Handbook|Shattering Strike": NO_FIGHT.format("breaking objects"),
    "epic_feat|Epic Level Handbook|Sneak Attack of Opportunity": "needs primitive: sneak attack (precision damage) on attacks of opportunity",
    "epic_feat|Epic Level Handbook|Spell Knowledge": NO_FIGHT.format("spells known, chosen when the sheet is built"),
    "epic_feat|Epic Level Handbook|Spell Stowaway": "needs primitive: effect triggered when another caster casts a chosen spell",
    "epic_feat|Epic Level Handbook|Spellcasting Harrier": "needs primitive: penalty on threatened foes' Concentration checks to cast defensively",
    "epic_feat|Epic Level Handbook|Spontaneous Domain Access": "needs primitive: spontaneous conversion of prepared spells",
    "epic_feat|Epic Level Handbook|Spontaneous Spell": "needs primitive: spontaneous conversion of prepared spells",
    "epic_feat|Epic Level Handbook|Storm of Throws": "needs primitive: one thrown attack against every foe in range",
    "epic_feat|Epic Level Handbook|Terrifying Rage": "needs primitive: rage state (opposed Intimidate panic aura)",
    "epic_feat|Epic Level Handbook|Trap Sense": NO_FIGHT.format("noticing traps"),
    "epic_feat|Epic Level Handbook|Two-Weapon Rend": "needs primitive: two-weapon fighting (rend when both weapons hit)",
    "epic_feat|Epic Level Handbook|Uncanny Accuracy": "needs primitive: ranged attacks ignoring cover and concealment",
    "epic_feat|Epic Level Handbook|Undead Mastery": "needs primitive: rebuke or command undead (Hit Dice commanded)",
    "feat|Races_of_the_Wild|ABLE SNIPER": "needs primitive: ranged attack bonus against flat-footed targets at range",
    "feat|Races_of_the_Dragon|ACCELERATE METAMAGIC": "needs primitive: full-round casting time of spontaneous metamagic spells",
    "feat|Complete_Mage|ACIDIC SPLATTER": _RESERVE,
    "feat|Tome_of_Battle|ADAPTIVE STYLE": "needs primitive: martial maneuvers readied (Tome of Battle)",
    "feat|Races_of_the_Wild|AERIAL SUPERIORITY": "needs primitive: AC bonus against foes with lower flight maneuverability",
    "feat|Complete_Psionic|AGGRESSIVE MIND": "needs primitive: feat-granted psi-like ability (mind thrust or psionic daze 1/day)",
    "feat|Races_of_the_Wild|AGILE ATHLETE": NO_FIGHT.format("climbing and jumping"),
    "feat|Complete_Mage|ALACRITOUS COGITATION": "needs primitive: spontaneous casting from an open prepared slot",
    "feat|Expanded_Psionics_Handbook|ALIGNED ATTACK": "needs primitive: alignment DR bypass (owner ruling pending); psionic focus extra 1d6",
    "feat|Complete_Warrior|AMSTRING": "needs primitive: sneak attack dice traded for a speed reduction",
    "feat|Complete_Champion|ANIMAL DEVOTION": "needs primitive: ability score modifier, speed and flight options (chosen per activation)",
    "feat|Complete_Psionic|ANTAGONIST": "needs primitive: feat-granted psi-like ability (energy ray or crystal shard 1/day)",
    "feat|Expanded_Psionics_Handbook|ANTIPSIONIC MAGIC": "needs primitive: caster level bonus against power resistance of psionic creatures only",
    "feat|Complete_Warrior|ANVIL OF THUNDER": "needs primitive: two-weapon fighting (daze save when both weapons hit one foe)",
    "feat|Complete_Adventurer|APPRAISE MAGIC VALUE": NO_FIGHT.format("identifying magic items"),
    "feat|Complete_Mage|AQUATIC BREATH": _RESERVE,
    "feat|PHB2|ARCANE CONSUMPTION": "needs primitive: next-spell-only save DC bonus; Constitution penalty and fatigue",
    "feat|Complete_Divine|ARCANE DISCIPLE": NO_FIGHT.format("domain spell list access"),
    "feat|PHB2|ARCANE FLOURISH": NO_FIGHT.format("Perform checks"),
    "feat|Complete_Warrior|ARCANE STRIKE": "needs primitive: per-hit dice damage bonus from a sacrificed spell (attack bonus capped by BAB)",
    "feat|PHB2|ARCANE TOUGHNESS": "needs primitive: reaction when reduced to 0 hit points (spell slot spent to heal)",
    "feat|Dragon_Magic|ARMOR OF SCALES": "needs primitive: ceremony buffs on allies (natural armor, non-stacking)",
    "feat|Complete_Warrior|ARTERIAL STRIKE": "needs primitive: sneak attack dice traded for bleeding damage",
    "feat|Complete_Adventurer|ASCETIC HUNTER": "needs primitive: favored-enemy condition; stunning attack DC; class levels stacking",
    "feat|Complete_Adventurer|ASCETIC KNIGHT": "needs primitive: class levels stacking for unarmed strike and smite evil damage (sheet totals)",
    "feat|Complete_Divine|AUGMENT HEALING": "needs primitive: healing spell modifier (+2 per spell level)",
    "feat|Tome_of_Battle|AVENGING STRIKE": "needs primitive: next-attack bonus against evil outsiders only",
    "feat|Complete_Champion|AWESOME SMITE": "needs primitive: smite modifier (tactical smite maneuvers)",
    "feat|Complete_Warrior|AXIOMATIC STRIKE": "needs primitive: extra damage dice against chaotic foes only (Stunning Fist uses)",
    "feat|Magic_of_Incarnum|AZURE ENMITY": "needs primitive: favored-enemy condition; essentia investment",
    "feat|Magic_of_Incarnum|AZURE TALENT": "needs primitive: essentia investment (bonus power points)",
    "feat|Magic_of_Incarnum|AZURE TOUCH": "needs primitive: lay on hands class feature; essentia investment",
    "feat|Magic_of_Incarnum|AZURE TOUGHNESS": "needs primitive: temporary hit points; essentia investment",
    "feat|Magic_of_Incarnum|AZURE TURNING": "needs primitive: turn undead (damage to turnable undead); essentia investment",
    "feat|Magic_of_Incarnum|AZURE WILD SHAPE": "needs primitive: wild shape; essentia investment",
    "feat|Complete_Arcane|Ability to cast": "needs primitive: take 10 on caster level checks (row spans Arcane Mastery and Arcane Preparation)",
    "feat|Weapons_of_Legacy|Able Sniper": "needs primitive: ranged attack bonus against flat-footed targets at range",
    "feat|Complete_Scoundrel|Acrobatic Backstab": "needs primitive: tumbling through a foe's space (foe flat-footed)",
    "feat|Complete_Scoundrel|Advantageous Avoidance": "needs primitive: force a foe's attack or confirmation reroll (luck rerolls)",
    "feat|Complete_Scoundrel|Agile Athlete": NO_FIGHT.format("climbing and jumping"),
    "feat|Complete_Champion|Aligned Strike": "needs primitive: alignment DR bypass (owner ruling pending)",
    "feat|Complete_Arcane|An explosive spell": "needs primitive: warmage edge class feature",
    "feat|Complete_Champion|Antiquarian": NO_FIGHT.format("appraising and identifying religious items"),
    "feat|SRD 3.5|Armor Proficiency (Light)": "engine built-in: proficiency is a sheet total",
    "feat|Complete_Scoundrel|Ascetic Stalker": "needs primitive: class levels stacking for ki pool, unarmed damage and ki strike (sheet totals)",
    "feat|Complete_Scoundrel|Assume Quirk": NO_FIGHT.format("disguise"),
    "feat|Complete_Scoundrel|Athlete": "needs primitive: one-check skill bonus spent as an immediate action (3/day)",
    "feat|PHB2|Attack": "needs primitive: readied charge against a charging foe",
    "feat|SRD 3.5|Augment Summoning": "needs primitive: ability score modifier on summoned creatures",
    "feat|Complete_Adventurer|Augmented Alchemy": NO_FIGHT.format("alchemical item creation"),
    "feat|Complete_Psionic|Automatic Quicken Power": "needs primitive: metapsionic by power level while psionically focused (focus not expended)",
    "feat|Races_of_the_Wild|BATTLE CASTING": "needs primitive: AC bonus triggered by casting a spell",
    "feat|Complete_Mage|BATTLECASTER DEFENSE": "needs primitive: tactical-feat trigger sequence (casting defensively)",
    "feat|Complete_Mage|BATTLECASTER OFFENSE": "needs primitive: tactical-feat trigger sequence (spell then melee on one foe)",
    "feat|Complete_Champion|BESTIAL CHARGE": "needs primitive: wild shape; charge (tactical maneuvers)",
    "feat|Tome_of_Magic|BIND VESTIGE, IMPROVED": "needs primitive: binder vestige pact",
    "feat|Dragon_Magic|BLACK DRAGON LINEAGE": "needs primitive: spell slot converted into a poison touch attack (fatigue and damage, repeats)",
    "feat|Tome_of_Battle|BLADE MEDITATION": "needs primitive: martial maneuvers (Tome of Battle)",
    "feat|Complete_Mage|BLADE OF FORCE": _RESERVE,
    "feat|Complete_Adventurer|BLINDSENSE": "needs primitive: wild shape uses spent for blindsense",
    "feat|PHB2|BLISTERING SPELL": "needs primitive: metamagic adding damage per spell level and a penalty on a failed save",
    "feat|Dragon_Magic|BLUE DRAGON LINEAGE": "needs primitive: spell slot converted into ranged touch attacks",
    "feat|Complete_Divine|BOAR’S FEROCITY": "needs primitive: acting while disabled or dying (wild shape use spent)",
    "feat|Expanded_Psionics_Handbook|BODY FUEL": "needs primitive: ability burn (power points recovered)",
    "feat|Complete_Mage|BOLT": _RESERVE,
    "feat|PHB2|BONDED FAMILIAR": "needs primitive: companion or summoned creature (familiar sharing damage)",
    "feat|Magic_of_Incarnum|BONUS ESSENTIA": "needs primitive: essentia investment",
    "feat|Magic_of_Incarnum|BONUS SOULMELD": "needs primitive: soulmelds (meldshaping)",
    "feat|Expanded_Psionics_Handbook|BOOST CONSTRUCT": "needs primitive: astral construct special abilities",
    "feat|Races_of_the_Wild|BORN FLYER": "needs primitive: checks and saves to maneuver or stay aloft in flight",
    "feat|Complete_Arcane|BORN OF THE THREE THUNDERS": "needs primitive: metamagic splitting damage into electricity and sonic with stun and prone saves",
    "feat|Complete_Mage|BORNE ALOFT": _RESERVE,
    "feat|PHB2|BOUNDING ASSAULT": "needs primitive: Spring Attack (two designated foes, extra attack at -5)",
    "feat|Complete_Adventurer|BRACHIATION": NO_FIGHT.format("moving through trees"),
    "feat|Dragon_Magic|BRASS DRAGON LINEAGE": "needs primitive: spell slot converted into a sleep effect (Hit Dice limit)",
    "feat|Dragon_Magic|BREATHSTEALER": "needs primitive: sneak attack dice traded to delay a breath weapon",
    "feat|Dragon_Magic|BRONZE DRAGON LINEAGE": "needs primitive: forced movement away from the holder (compulsion)",
    "feat|PHB2|BRUTAL STRIKE": "needs primitive: sickened condition on a Power Attack hit (DC from Power Attack damage)",
    "feat|Complete_Adventurer|BRUTAL THROW": "needs primitive: thrown attacks with Strength (a sheet attack profile's ability_terms)",
    "feat|Expanded_Psionics_Handbook|BURROWING POWER": "needs primitive: walls and barriers (line of effect)",
    "feat|PHB2|Bash, Shield Specializarion": "needs primitive: two-weapon fighting (shield bash penalties)",
    "feat|Complete_Warrior|Benefit; When": "source: row spans several feats (caption text, OCR damage)",
    "feat|Weapons_of_Legacy|Bloodcrier’s Hammer fell out": "needs primitive: weapon size category",
    "feat|Tome_of_Battle|CALM": "needs primitive: duel of wills (Tome of Battle)",
    "feat|Races_of_the_Wild|CATFOLK POUNCE": "needs primitive: charge (full attack after a charge against a flat-footed foe)",
    "feat|Complete_Warrior|CAVALRY CHARGER": "needs primitive: mounted combat",
    "feat|PHB2|CELESTIAL SORCERER HERITAGE": "needs primitive: save bonus against a descriptor (electricity, petrification)",
    "feat|PHB2|CELESTIAL SORCERER LANCE": "needs primitive: spell slot converted into a line of damage against evil creatures only",
    "feat|Races_of_the_Wild|CENTAUR TRAMPLE": "needs primitive: overrun",
    "feat|Expanded_Psionics_Handbook|CHAIN POWER": "needs primitive: chained secondary targets (half damage)",
    "feat|Complete_Arcane|CHAIN SPELL": "needs primitive: chained secondary targets (half damage)",
    "feat|Weapons_of_Legacy|CHANNEL LEGACY": "needs primitive: weapon-of-legacy item",
})


# ---------------------------------------------------------------- corpus pass 4
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 4).
add("feat|PHB2|CROSSBOW SNIPER",
    dict(weapon("Crossbow Sniper", ("bonus", "$half_dex")),
         params=["weapon", "dex_bonus"], derive={"half_dex": "dex_bonus // 2"},
         sample={"weapon": "Light Crossbow", "dex_bonus": 4},
         omits="the crossbow must be one the holder has Weapon Focus with; "
               "skirmish and sneak attack range raised to 60 feet"))
add("feat|Complete_Arcane|Collegiate Wizard",
    modifier("Collegiate Wizard", ("skill.knowledge_arcana", 2),
             omits="the extra spells known and added to the spellbook"))
add("feat|Dragon_Magic|DRACONIC SENSES",
    dict(modifier("Draconic Senses", ("skill.listen", "$draconic_feats"),
                  ("skill.search", "$draconic_feats"), ("skill.spot", "$draconic_feats")),
         params=["draconic_feats"], sample={"draconic_feats": 2},
         omits="low-light vision; darkvision 60 feet with three draconic feats; "
               "blindsense 20 feet with four"))
add("feat|Races_of_the_Dragon|DRACONIC ARCANE GRACE",
    dict(kind="reaction",
         rule=dict(time="pre_save", cost={"spell_slots": 1},
                   effects=[dict(op="save_bonus", value="$slot_level")]),
         params=["slot_level"], sample={"slot_level": 2}, needs=["spell_slots"],
         omits="the bonus also covering later saves until the start of the next turn; "
               "the sheet names the arcane slot level given up"))

_TURN = "needs primitive: turn or rebuke undead attempt spent on {}"
_ESS = "needs primitive: essentia investment ({})"
G.update({
    "feat|SRD 3.5|Cleave": "engine built-in: roster cleave from the qualified feat (extra attack after a foe drops)",
    "feat|SRD 3.5|Combat Reflexes": "engine built-in: extra attacks of opportunity from the qualified feat",
    "feat|Complete_Scoundrel|Clever Improviser": NO_FIGHT.format("Disable Device and Open Lock without tools"),
    "feat|Complete_Scoundrel|Collector of Stories": NO_FIGHT.format("Knowledge checks to identify creatures"),
    "feat|Complete_Warrior|DESTRUCTIVE RAGE": NO_FIGHT.format("breaking doors and objects"),
    "feat|Complete_Champion|Champion of the Wild": NO_FIGHT.format("bonus feat selection, chosen when the sheet is built"),
    "feat|Complete_Adventurer|DISGUISE SPELL": NO_FIGHT.format("hiding from onlookers that a spell is cast"),
    "feat|Complete_Arcane|DRACONIC LEGACY": NO_FIGHT.format("spells known, chosen when the sheet is built"),
    "feat|Expanded_Psionics_Handbook|CHAOTIC MIND": "needs primitive: foes' insight bonuses from psionic sources ignored against the holder",
    "feat|Complete_Champion|CHARNEL MIASMA": _RESERVE,
    "feat|Complete_Divine|CHEETAH’S SPEED": "needs primitive: wild shape use spent on a speed change",
    "feat|PHB2|CIRCLE OF BLADES": "needs primitive: teamwork benefits (readied attack with the task leader)",
    "feat|Complete_Mage|CLAP OF THUNDER": _RESERVE,
    "feat|Tome_of_Battle|CLARION COMMANDER": "needs primitive: tactical-feat trigger sequence (skill check then hit next turn)",
    "feat|Complete_Warrior|CLEVER WRESTLING": "needs primitive: grapple escape bonus by opponent size",
    "feat|Complete_Adventurer|CLIMB LIKE AN APE": "needs primitive: wild shape use spent on a climb speed",
    "feat|Expanded_Psionics_Handbook|CLOAK DANCE": "needs primitive: move-action self buff (concealment until the next turn)",
    "feat|Complete_Warrior|CLOSE-~QUARTERS FIGHTING": "needs primitive: attack of opportunity against a grapple attempt (damage foils the grapple)",
    "feat|Expanded_Psionics_Handbook|CLOSED MIND": "needs primitive: save bonus against psionic powers only",
    "feat|Complete_Mage|CLOUDY CONJURATION": "needs primitive: sickening cloud placed when casting a conjuration spell",
    "feat|Complete_Mage|CLUTCH OF EARTH": _RESERVE,
    "feat|Magic_of_Incarnum|COBALT CHARGE": _ESS.format("attack and damage on charges"),
    "feat|Magic_of_Incarnum|COBALT CRITICAL": _ESS.format("critical confirmation and critical damage"),
    "feat|Magic_of_Incarnum|COBALT POWER": _ESS.format("bull rush, overrun, sunder and Power Attack damage"),
    "feat|Magic_of_Incarnum|COBALT PRECISION": _ESS.format("ranged critical confirmation and damage within 30 feet"),
    "feat|Magic_of_Incarnum|COBALT RAGE": _ESS.format("damage and Will saves while raging"),
    "feat|PHB2|COMBAT ACROBAT": "needs primitive: difficult terrain and standing from prone (Balance checks)",
    "feat|PHB2|COMBAT AWARENESS": "needs primitive: combat focus state (blindsight with three combat form feats)",
    "feat|Complete_Warrior|COMBAT BRUTE": "needs primitive: tactical-feat trigger sequence (bull rush, sunder, charge)",
    "feat|PHB2|COMBAT CLOAK EXPERT": "needs primitive: tactical-feat trigger sequence (cloak maneuvers)",
    "feat|PHB2|COMBAT FAMILIAR": "needs primitive: companion or summoned creature (familiar delivering touch spells)",
    "feat|PHB2|COMBAT FOCUS": "needs primitive: combat focus state (entered on the first hit of an encounter)",
    "feat|PHB2|COMBAT PANACHE": "needs primitive: tactical-feat trigger sequence (Bluff and Intimidate maneuvers)",
    "feat|PHB2|COMBAT STABILITY": "needs primitive: bonus to resist bull rush, disarm, grapple, overrun and trip",
    "feat|PHB2|COMBAT TACTICIAN": "needs primitive: damage bonus when neither side threatened the other at turn start",
    "feat|PHB2|COMPANION SPELLBOND": "needs primitive: companion or summoned creature (share spells range)",
    "feat|Races_of_the_Wild|CONFOUND THE BIG FOLK": "needs primitive: tactical-feat trigger sequence (entering a larger foe's square)",
    "feat|Complete_Divine|CONSECRATE SPELL": "needs primitive: metamagic splitting damage into untyped divine damage",
    "feat|Complete_Arcane|COOPERATIVE SPELL": "needs primitive: metamagic cast jointly by adjacent casters",
    "feat|Races_of_the_Wild|COORDINATED STRIKE": "needs primitive: companion or summoned creature (attack bonus on its target)",
    "feat|Complete_Divine|CORRUPT SPELL": "needs primitive: metamagic splitting damage into untyped divine damage",
    "feat|Complete_Adventurer|COUGAR’S VISION": "needs primitive: wild shape use spent on Spot and low-light vision",
    "feat|Complete_Warrior|CRESCENT MOON": "needs primitive: two-weapon fighting (free disarm when both weapons hit)",
    "feat|PHB2|CROWDED CHARGE": "needs primitive: teamwork benefits (charging through allies)",
    "feat|PHB2|CRUSHING STRIKE": "needs primitive: cumulative attack bonus per hit during a full attack",
    "feat|PHB2|CUNNING EVASION": "needs primitive: Hide check and 5-foot step after evading an area attack",
    "feat|Weapons_of_Legacy|CURATIVE LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|Complete_Scoundrel|Chord of Distraction": "needs primitive: bardic music uses spent to make a foe flat-footed against an ally",
    "feat|Complete_Scoundrel|Clarity of Vision": "needs primitive: pinpointing invisible creatures on a swift Spot check",
    "feat|Complete_Warrior|Combat Archery": "needs primitive: attacks of opportunity provoked by ranged attacks",
    "feat|SRD 3.5|Combat Casting": "needs primitive: Concentration bonus only when casting defensively or grappled",
    "feat|Complete_Warrior|Combat Insight": "needs primitive: Intelligence instead of Strength on melee damage (a sheet attack profile's ability_terms)",
    "feat|Complete_Scoundrel|Conceal Spellcasting": "needs primitive: attacks of opportunity provoked by casting (opposed Sleight of Hand)",
    "feat|Complete_Scoundrel|Concussion Attack": "needs primitive: sneak attack dice traded for Int and Wis check penalties",
    "feat|Complete_Scoundrel|Cool Head": "needs primitive: skill tricks",
    "feat|Complete_Scoundrel|Corner Perch": "needs primitive: climbing in a fight (braced with hands free)",
    "feat|Races_of_the_Wild|DALLAH THAUN’S LUCK": "needs primitive: one-save bonus with a penalty on every later save that day",
    "feat|PHB2|DAMPEN SPELL": "needs primitive: counterspelling (spell slot spent to lower a foe's save DC)",
    "feat|Complete_Adventurer|DANGER SENSE": "needs primitive: initiative reroll",
    "feat|Complete_Warrior|DASH": "needs primitive: speed modifier",
    "feat|Complete_Psionic|DAZZLING ENERGY": "needs primitive: dazzled rider on single-target energy powers",
    "feat|Complete_Mage|DAZZLING ILLUSION": "needs primitive: dazzling every foe within 30 feet when casting an illusion",
    "feat|Complete_Adventurer|DEATH BLOW": "needs primitive: coup de grace",
    "feat|Complete_Champion|DEATH DEVOTION": "needs primitive: negative levels on a weapon hit",
    "feat|PHB2|DECISIVE STRIKE": "needs primitive: monk alternative class feature (single double-damage attack)",
    "feat|Complete_Psionic|DEEP VISION": "needs primitive: psionic focus state (darkvision range)",
    "feat|Races_of_the_Wild|DEFENSIVE ARCHERY": "needs primitive: AC against attacks of opportunity only",
    "feat|Complete_Psionic|DEFENSIVE SHELL": "needs primitive: feat-granted psi-like ability (force screen or empty mind 1/day)",
    "feat|Complete_Warrior|DEFENSIVE STRIKE": "needs primitive: fighting defensively or total defense (attack bonus after a foe misses)",
    "feat|PHB2|DEFENSIVE SWEEP": "needs primitive: attack of opportunity against a foe that stays adjacent",
    "feat|Complete_Warrior|DEFENSIVE THROW": "needs primitive: trip as a reaction to a designated foe's miss",
    "feat|Complete_Adventurer|DEFT OPPORTUNIST": "needs primitive: attack bonus on attacks of opportunity only",
    "feat|Complete_Adventurer|DEFT STRIKE": "needs primitive: next attack ignoring armor and natural armor (Spot check)",
    "feat|Complete_Mage|DELAY POTION": "needs primitive: delayed potion activated as a swift action",
    "feat|Complete_Arcane|DELAY SPELL": "needs primitive: metamagic delaying a spell 1 to 5 rounds",
    "feat|Tome_of_Battle|DESERT FIRE": "needs primitive: martial maneuvers (Tome of Battle)",
    "feat|Tome_of_Battle|DESERT WIND DODGE": "needs primitive: AC and fire damage after moving 10 feet",
    "feat|Complete_Champion|DESTRUCTION DEVOTION": "needs primitive: armor bonus reduction on a melee hit",
    "feat|Complete_Adventurer|DEVOTED INQUISITOR": "needs primitive: daze save when sneak attack and smite evil land together",
    "feat|Complete_Adventurer|DEVOTED PERFORMER": "needs primitive: class levels stacking for smite evil and bardic music (sheet totals)",
    "feat|Complete_Adventurer|DEVOTED TRACKER": "needs primitive: class levels stacking for smite evil; companion or summoned creature",
    "feat|Complete_Mage|DIMENSIONAL JAUNT": _RESERVE,
    "feat|Complete_Mage|DIMENSIONAL REACH": _RESERVE,
    "feat|Complete_Psionic|DIRE STUN": "needs primitive: lurk augment class feature",
    "feat|Complete_Divine|DISCIPLE OF THE SUN": "needs primitive: turn or rebuke undead (destroying instead of turning)",
    "feat|Complete_Warrior|DIVINE CLEANSING": _TURN.format("a Fortitude bonus for allies (standard action)"),
    "feat|PHB2|DIVINE JUSTICE": _TURN.format("returning a marked foe's damage"),
    "feat|Complete_Divine|DIVINE METAMAGIC": _TURN.format("metamagic"),
    "feat|Complete_Warrior|DIVINE RESISTANCE": _TURN.format("energy resistance for allies"),
    "feat|Complete_Divine|DIVINE SPELL POWER": _TURN.format("a caster level change from a turning check"),
    "feat|PHB2|DIVINE WARD": _TURN.format("touch spells at short range on a warded ally"),
    "feat|Races_of_the_Wild|DIVING CHARGE": "needs primitive: charge (diving charge damage by fly speed)",
    "feat|Complete_Divine|DOMAIN FOCUS": "needs primitive: caster level bonus for domain-slot spells only",
    "feat|Complete_Divine|DOMAIN SPONTANEITY": "needs primitive: spontaneous conversion of prepared spells",
    "feat|Complete_Psionic|DORJE MASTERY": "needs primitive: dorje use (augmented power points or DC)",
    "feat|Magic_of_Incarnum|DOUBLE CHAKRA": "needs primitive: soulmelds (meldshaping)",
    "feat|Complete_Arcane|DOUBLE WAND WIELDER": "needs primitive: wand use (two wands as a full-round action)",
    "feat|Dragon_Magic|DRACONIC AURA": "needs primitive: aura buffing allies within 30 feet",
    "feat|Complete_Arcane|DRACONIC BREATH": "needs primitive: spell slot converted into a breath weapon (2d6 per slot level, Reflex half)",
    "feat|Races_of_the_Dragon|DRACONIC BREATH": "needs primitive: spell slot converted into a breath weapon (2d6 per slot level, Reflex half)",
    "feat|Races_of_the_Dragon|DRACONIC CLAW": "needs primitive: swift claw attack after casting a spell",
    "feat|Complete_Arcane|DRACONIC FLIGHT": "needs primitive: fly speed for the rest of the turn after casting",
    "feat|Races_of_the_Dragon|DRACONIC FLIGHT": "needs primitive: fly speed for the rest of the turn after casting",
    "feat|Complete_Arcane|DRACONIC HERITAGE": "needs primitive: save bonus against a descriptor (sleep, paralysis, heritage energy)",
    "feat|Dragon_Magic|DRACONIC HERITAGE": "needs primitive: save bonus against a descriptor (sleep, paralysis, heritage energy)",
    "feat|Races_of_the_Dragon|DRACONIC HERITAGE": "needs primitive: save bonus against a descriptor (sleep, paralysis, heritage energy)",
    "feat|Races_of_the_Dragon|DRACONIC PERSUASION": "needs primitive: next-check skill bonus after casting an arcane spell",
    "feat|Complete_Arcane|DRACONIC PRESENCE": "needs primitive: shaken aura triggered by casting an arcane spell",
    "feat|Races_of_the_Dragon|DRACONIC PRESENCE": "needs primitive: shaken aura triggered by casting an arcane spell",
    "feat|Races_of_the_Dragon|DRAGON BREATH": "needs primitive: breath weapon recharge (every 1d4 rounds)",
})


# ---------------------------------------------------------------- corpus pass 5
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 5): feats D
# to F. None states a fight effect the engine's primitives express whole.
_WS = "needs primitive: wild shape use spent on {}"
_BREATH = "needs primitive: breath weapon use spent on {}"
_AMBUSH = "needs primitive: sneak attack dice traded for {}"
_ECTOPIC = "needs primitive: astral construct summons (form adding {})"
_PSI_USES = "needs primitive: extra daily uses of a racial psi-like ability ({})"
_TRUE = "needs primitive: binder, truenamer or shadowcaster magic ({})"
_SUPER = "needs primitive: supernatural-ability alteration ({})"
G.update({
    "feat|Unearthed_Arcana|Distinctive": NO_FIGHT.format(
        "Reputation and Disguise checks; the export row is empty, read from the UA scan"),
    "feat|Complete_Warrior|EAGLE CLAW ATTACK": NO_FIGHT.format("unarmed damage against objects"),
    "feat|Complete_Warrior|Epic Sunder": NO_FIGHT.format("damage and Strength checks against objects"),
    "feat|Expanded_Psionics_Handbook|EXPANDED KNOWLEDGE": NO_FIGHT.format("powers known, chosen when the sheet is built"),
    "feat|Expanded_Psionics_Handbook|Epic Expanded Knowledge": NO_FIGHT.format("powers known, chosen when the sheet is built"),
    "feat|Complete_Arcane|EXTRA INVOCATION": NO_FIGHT.format("invocations known, chosen when the sheet is built"),
    "feat|SRD 3.5|Endurance": NO_FIGHT.format("running, forced march, holding breath, starvation and weather"),
    "feat|SRD 3.5|Eschew Materials": NO_FIGHT.format("cheap material components"),
    "feat|Complete_Warrior|FASTER HEALING": NO_FIGHT.format("natural healing while resting"),
    "feat|PHB2|EXPERT MOUNTAINEERS": NO_FIGHT.format("team climbing"),
    "feat|Tome_of_Magic|EXPEL VESTIGE": NO_FIGHT.format("rebinding a vestige by its summoning ritual"),
    "feat|Dragon_Magic|DRAGONFIRE CHANNELING": "needs primitive: turn or rebuke attempt spent on a 15-foot cone (half fire, half sacred damage)",
    "feat|Dragon_Magic|DRAGONFIRE STRIKE": "needs primitive: sneak attack, sudden strike or skirmish dice turned to energy (+1d6)",
    "feat|PHB2|DRIVING ATTACK": "needs primitive: bull rush on a hit using the damage bonus (single full-round attack)",
    "feat|Complete_Psionic|DROMITE BARRIER": "needs primitive: energy ray uses spent on a wall of energy",
    "feat|Complete_Psionic|DROMITE RAY": _PSI_USES.format("energy ray"),
    "feat|Complete_Mage|DROWNING GLANCE": _RESERVE,
    "feat|Complete_Psionic|DUAL DORJE": "needs primitive: dorje use (two dorjes as a full-round action)",
    "feat|Complete_Adventurer|DUAL STRIKE": "needs primitive: two-weapon fighting (both weapons on one attack roll)",
    "feat|Complete_Psionic|DUERGAR EXPANSION": _PSI_USES.format("expansion"),
    "feat|Complete_Psionic|DUERGAR INVISIBILITY": _PSI_USES.format("invisibility"),
    "feat|Complete_Scoundrel|Daring Outlaw": "needs primitive: class levels stacking for grace, swashbuckler dodge and sneak attack (sheet totals)",
    "feat|Complete_Scoundrel|Deadly Defense": "needs primitive: fighting defensively or Combat Expertise (+1d6 with light or finesse weapons)",
    "feat|Complete_Scoundrel|Deafening Strike": _AMBUSH.format("deafness for 3 rounds"),
    "feat|Complete_Champion|Death’s Ruin": "needs primitive: sneak attack against undead at half dice",
    "feat|SRD 3.5|Diehard": "needs primitive: acting as disabled at negative hit points instead of dying",
    "feat|Complete_Scoundrel|Disemboweling Strike": _AMBUSH.format("Constitution damage"),
    "feat|Complete_Scoundrel|Dismount Attack": "needs primitive: mounted combat (charge from a fast dismount)",
    "feat|Complete_Champion|Divine Companion": "needs primitive: spell energy stored in a spirit companion",
    "feat|Complete_Champion|Domain Access": "needs primitive: cleric domain granted power and domain spells",
    "feat|Complete_Champion|Domain Granted Power": "needs primitive: cleric domain granted power",
    "feat|Races_of_the_Dragon|Draconic Rite of Passage": "needs primitive: feat-granted spell-like ability (a chosen 1st-level sorcerer spell 1/day)",
    "feat|Complete_Scoundrel|Dumb Luck": "needs primitive: luck reroll spent to turn a natural 1 save into a natural 20",
    "feat|Complete_Divine|EAGLE’S WINGS": _WS.format("a 60-foot fly speed"),
    "feat|Complete_Warrior|EAKENING TOUGH": "needs primitive: Stunning Fist use spent on a -6 Strength penalty instead of damage",
    "feat|Complete_Adventurer|EAR THE UNSEEN": "needs primitive: pinpointing hidden foes on a Listen check",
    "feat|Complete_Champion|EARTH DEVOTION": "needs primitive: difficult terrain (ignored or created)",
    "feat|PHB2|EARTHBOUND SPELL": "needs primitive: metamagic placing a spell as a triggered ward",
    "feat|Complete_Warrior|EARTH’S EMBRACE": "needs primitive: pin in a grapple (+1d12 each round the pin holds)",
    "feat|PHB2|EINHANDER": "needs primitive: tactical-feat trigger sequence (narrow profile, off-hand balance, hand swap)",
    "feat|Complete_Psionic|ELAN RETAINMENT": "needs primitive: psionic focus state (kept for 3 power points)",
    "feat|Complete_Champion|ELEMENTAL ESSENCE": _WS.format("+1d6 energy damage and resistance 5"),
    "feat|Complete_Divine|ELEMENTAL SMITING": "needs primitive: turn elementals attempt spent on damage against elementals",
    "feat|Races_of_the_Wild|ELF DILETTANTE": "needs primitive: bonus on untrained skill checks only",
    "feat|PHB2|ELUSIVE ATTACK": "needs primitive: single attack as a full-round action for a dodge bonus",
    "feat|Complete_Warrior|ELUSIVE TARGET": "needs primitive: tactical-feat trigger sequence (Dodge-designated foe maneuvers)",
    "feat|PHB2|ELVEN SPELL LORE": "needs primitive: dispel caster level check bonus; energy type chosen per prepared spell",
    "feat|Weapons_of_Legacy|EMPOWER LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|Tome_of_Magic|EMPOWER MYSTERY": _TRUE.format("empowered mystery"),
    "feat|Tome_of_Magic|EMPOWER SUPERNATURAL ABILITY": _SUPER.format("empowered 1/day"),
    "feat|Complete_Divine|EMPOWER TURNING": "needs primitive: turn or rebuke undead (turning damage x1.5)",
    "feat|Tome_of_Magic|EMPOWER UTTERANCE": _TRUE.format("empowered utterance"),
    "feat|Complete_Psionic|ENERGIZE ARMOR": "needs primitive: psionic focus spent on resistance 10 against one energy attack",
    "feat|Complete_Mage|ENERGY ABJURATION": "needs primitive: energy resistance gained by casting an abjuration spell",
    "feat|Complete_Arcane|ENERGY ADMIXTURE": "needs primitive: metamagic adding a second energy type",
    "feat|Complete_Mage|ENERGY GESTALT": "needs primitive: tactical-feat trigger sequence (energy spells in successive rounds)",
    "feat|Complete_Psionic|ENERVATION ENDURANCE": "needs primitive: wild surge and psychic enervation",
    "feat|Complete_Psionic|ENHANCED BENEFICENCE": "needs primitive: psychic aura class feature (radius)",
    "feat|Tome_of_Magic|ENLARGE MYSTERY": _TRUE.format("enlarged mystery"),
    "feat|Tome_of_Magic|ENLARGE SUPERNATURAL ABILITY": _SUPER.format("range doubled 1/day"),
    "feat|Tome_of_Magic|ENLARGE UTTERANCE": _TRUE.format("enlarged utterance"),
    "feat|Races_of_the_Dragon|ENTANGLING EXHALATION": _BREATH.format("entangling energy (half damage, 1d6 a round)"),
    "feat|Complete_Psionic|ENVOY COGNIZANCE": "needs primitive: companion or summoned creature (manifester level while the envoy is adjacent)",
    "feat|Magic_of_Incarnum|EPIC ESSENTIA": "needs primitive: essentia investment (3 essentia points)",
    "feat|Complete_Arcane|EPIC FEATS": "source: row is a chapter header bundling several epic metamagic feats, not one feat",
    "feat|Weapons_of_Legacy|EPIC LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|Tome_of_Battle|EVASIVE REFLEXES": "needs primitive: 5-foot step taken in place of an attack of opportunity",
    "feat|Races_of_the_Dragon|EXHALED BARRIER": _BREATH.format("a wall of energy"),
    "feat|Races_of_the_Dragon|EXHALED IMMUNITY": _BREATH.format("an ally's energy immunity"),
    "feat|Magic_of_Incarnum|EXPANDED SOULMELD CAPACITY": "needs primitive: soulmelds (meldshaping)",
    "feat|Races_of_the_Wild|EXPEDITIOUS DODGE": "needs primitive: dodge bonus after moving 40 feet in a turn",
    "feat|Complete_Arcane|EXPLOSIVE SPELL": "needs primitive: metamagic pushing foes out of an area (prone, 1d6 per 10 feet)",
    "feat|Tome_of_Magic|EXTEND MYSTERY": _TRUE.format("extended mystery"),
    "feat|Complete_Warrior|EXTEND RAGE": "needs primitive: rage state (5 more rounds)",
    "feat|Complete_Scoundrel|Extend Rage": "needs primitive: rage state (5 more rounds)",
    "feat|Tome_of_Magic|EXTEND SUPERNATURAL ABILITY": _SUPER.format("duration doubled 1/day"),
    "feat|Tome_of_Magic|EXTEND UTTERANCE": _TRUE.format("extended utterance"),
    "feat|Magic_of_Incarnum|EXTRA CHAKRA BIND": "needs primitive: soulmelds (chakra binds)",
    "feat|Races_of_the_Dragon|EXTRA EXHALATION": "needs primitive: breath weapon (one more use a day, 1d4-round recharge)",
    "feat|Complete_Adventurer|EXTRA MUSIC": "needs primitive: bardic music (4 more uses a day)",
    "feat|Complete_Arcane|EXTRA SLOT": "needs primitive: spell slot added to a sheet's daily slots",
    "feat|Complete_Arcane|EXTRA SPELL SECRET": "needs primitive: metamagic fixed on one known spell",
    "feat|Complete_Warrior|EXTRA STUNNING": "needs primitive: Stunning Fist uses (3 more a day)",
    "feat|Complete_Divine|EXTRA WILD SHAPE": "needs primitive: wild shape (2 more uses a day)",
    "feat|Complete_Adventurer|EXTRAORDINARY CONCENTRATION": "needs primitive: concentration on a spell as a move or swift action",
    "feat|Complete_Adventurer|EXTRAORDINARY SPELL AIM": "needs primitive: one creature excluded from a spell's area (Spellcraft check)",
    "feat|Complete_Warrior|EYES IN THE BACK OF YOUR HEAD": "needs primitive: flanking condition (flanking bonus denied)",
    "feat|Complete_Scoundrel|Easy Escape": "needs primitive: Escape Artist bonus against a grapple by opponent size",
    "feat|Complete_Psionic|Ectopic Form (Agile Loper)": _ECTOPIC.format("+4 initiative and +20 feet speed"),
    "feat|Complete_Psionic|Ectopic Form (Alabaster Aerial)": _ECTOPIC.format("a fly speed"),
    "feat|Complete_Psionic|Ectopic Form (Amber Tunneler)": _ECTOPIC.format("a burrow speed"),
    "feat|Complete_Psionic|Ectopic Form (Anathemic Carapace)": _ECTOPIC.format("a death burst"),
    "feat|Complete_Psionic|Ectopic Form (Astral Aquan)": _ECTOPIC.format("a swim speed"),
    "feat|Complete_Psionic|Ectopic Form (Ebony Stinger)": _ECTOPIC.format("Constitution damage on its attacks"),
    "feat|Complete_Scoundrel|Eldritch Erosion": _AMBUSH.format("spell and power resistance -5"),
    "feat|Complete_Scoundrel|Enduring Ki": "needs primitive: ninja ki power uses",
    "feat|Complete_Divine|Epic Devotion": "needs primitive: save bonus against spells of one alignment descriptor",
    "feat|Complete_Psionic|Epic Psionic Endowment": "needs primitive: psionic focus spent on a power's save DC",
    "feat|Expanded_Psionics_Handbook|Epic Psionic Focus": "needs primitive: psionic focus spent on two feats at once",
    "feat|Complete_Scoundrel|Epic of the Lost King": "needs primitive: bardic music uses spent to remove fatigue",
    "feat|Complete_Scoundrel|Escape Attack": "needs primitive: swift attack after escaping a grapple",
    "feat|Complete_Scoundrel|Expanded Ki Pool": "needs primitive: ninja ki power uses",
    "feat|SRD 3.5|Extra Turning": "needs primitive: turn or rebuke undead (4 more uses a day)",
    "feat|Complete_Scoundrel|Extreme Leap": "needs primitive: movement (10 feet more after a long jump)",
    "feat|Complete_Mage|FACE-CHANGER": "needs primitive: reserve feat (highest spell available); caster level for glamer spells only",
    "feat|PHB2|FADE INTO VIOLENCE": "needs primitive: redirecting a foe's attacks to an ally (opposed Bluff)",
    "feat|Tome_of_Battle|FAITH UNSWERVING": "needs primitive: tactical-feat trigger sequence (Devoted Spirit options)",
    "feat|Tome_of_Battle|FALLING SUN ATTACK": "needs primitive: martial maneuvers (Setting Sun strikes as stunning attacks)",
    "feat|Complete_Mage|FAVORED MAGIC FOE": "needs primitive: favored-enemy condition (spell resistance checks and save penalty)",
    "feat|Tome_of_Magic|FAVORED MYSTERY": _TRUE.format("favored mystery"),
    "feat|Complete_Warrior|FAVORED POWER ATTACK": "needs primitive: Power Attack against favored enemies (double or triple damage)",
    "feat|Tome_of_Magic|FAVORED VESTIGE": _TRUE.format("binder level for one vestige"),
    "feat|Tome_of_Magic|FAVORED VESTIGE FOCUS": _TRUE.format("vestige ability DC"),
    "feat|Complete_Mage|FEARSOME NECROMANCY": "needs primitive: shaken rider on any necromancy spell save",
    "feat|Expanded_Psionics_Handbook|FELL SHOT": "needs primitive: psionic focus spent on a ranged touch attack",
    "feat|Complete_Mage|FEY HERITAGE": "needs primitive: save bonus against a descriptor (enchantment)",
})


# ---------------------------------------------------------------- corpus pass 6
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 6): feats F
# to I. Three translate; the rest are no-combat verdicts or name the piece
# they need.
add("feat|Complete_Arcane|GUARDIAN SPIRIT",
    dict(kind="reaction",
         rule=dict(time="save", cost={"codex.guardian_spirit": 1}, effects=[dict(op="reroll")]),
         pools=pool("codex.guardian_spirit"),
         omits="the two initiative rerolls a day; the watchful spirit class feature it needs"))
add("feat|PHB2|INFERNAL SORCERER HOWL",
    dict(kind="activated",
         rule=dict(time="main", cost={"spell_slots": 1},
                   effects=[dict(op="energy", value="$howl_dice", kind="sonic", target="other",
                                 save="fort", dc="$howl_dc", half=True, cone=30)]),
         params=["spell_level", "cha_mod"], dice={"howl_dice": ["spell_level", 6]},
         derive={"howl_dc": "10 + spell_level + cha_mod"},
         sample={"spell_level": 3, "cha_mod": 4}, needs=["spell_slots"],
         omits="the action is not stated: taken as a standard action"))
add("feat|Complete_Arcane|FORTIFY SPELL",
    meta("penetration", 1, value=2,
         omits="slots more than one level higher (+2 more per level): the sheet uses one"))

_SLA = "needs primitive: feat-granted spell-like abilities ({} 1/day each)"
_GITH = "needs primitive: racial psi-like ability uses traded for another power ({})"
_SLOT = "needs primitive: arcane spell slot spent on {}"
G.update({
    "feat|Races_of_the_Wild|FOCUSED MIND": NO_FIGHT.format("Intelligence checks taken 10 or 20"),
    "feat|Complete_Scoundrel|Freerunner": NO_FIGHT.format("skill tricks known, chosen when the sheet is built"),
    "feat|PHB2|GROUP TRANCE": NO_FIGHT.format("resting by trance"),
    "feat|Tome_of_Magic|IGNORE SPECIAL REQUIREMENTS": NO_FIGHT.format("vestige pact requirements"),
    "feat|Tome_of_Magic|IMPROVED BINDING": NO_FIGHT.format("which vestiges can be bound"),
    "feat|Complete_Psionic|ILLITHID LEGACY": NO_FIGHT.format("powers known, chosen when the sheet is built"),
    "feat|Complete_Champion|Holy Warrior": NO_FIGHT.format("paladin bonus feats in place of spells, chosen when the sheet is built"),
    "feat|Complete_Adventurer|IMPROVED SWIMMING": NO_FIGHT.format("swimming speed"),
    "feat|Complete_Mage|FEY LEGACY": _SLA.format("confusion, dimension door, summon nature's ally V"),
    "feat|Complete_Mage|FEY PRESENCE": _SLA.format("charm monster, deep slumber, disguise self"),
    "feat|Complete_Mage|FEY SKIN": "needs primitive: DR bypass (cold iron; owner ruling pending); DR scaling with heritage feats",
    "feat|Complete_Mage|FIENDISH HERITAGE": "needs primitive: save bonus against a descriptor (poison; effects of good creatures)",
    "feat|Complete_Mage|FIENDISH LEGACY": _SLA.format("teleport, summon monster V, unholy blight"),
    "feat|Complete_Mage|FIENDISH PRESENCE": _SLA.format("cause fear, detect thoughts, suggestion"),
    "feat|Complete_Mage|FIENDISH RESISTANCE": "needs primitive: energy resistance (acid and fire, 3 per heritage feat)",
    "feat|Complete_Mage|FIERY BURST": _RESERVE + "; fire burst 1d6 per spell level",
    "feat|PHB2|FIERY FIST": "needs primitive: Stunning Fist use spent on +1d6 fire on unarmed strikes",
    "feat|PHB2|FIERY KI DEFENSE": "needs primitive: Stunning Fist use spent on 1d6 fire to melee attackers",
    "feat|Complete_Champion|FIRE DEVOTION": "needs primitive: fire damage rider on melee hits; ignite damage over time",
    "feat|Complete_Warrior|FISTS OF IRON": "needs primitive: Stunning Fist use spent on +1d6 unarmed damage",
    "feat|PHB2|FLASH FROST SPELL": "needs primitive: metamagic adding damage per spell level and slippery terrain",
    "feat|PHB2|FLAY": "needs primitive: Power Attack rider (Fort save or -2 attacks) against foes without armor",
    "feat|Complete_Warrior|FLEET OF FOOT": "needs primitive: charge path geometry (one turn while charging)",
    "feat|Complete_Warrior|FLYING KICK": "needs primitive: charge (+1d12 unarmed damage)",
    "feat|Complete_Psionic|FOCUSED": "needs primitive: soulknife psychic strike (one more die)",
    "feat|Tome_of_Magic|FOCUSED LEXICON": _TRUE.format("utterance DC against a creature type"),
    "feat|Complete_Psionic|FOCUSED PERCEPTION": "needs primitive: psionic focus spent on blindsense for 1 round",
    "feat|Complete_Psionic|FOCUSED SHIELD": "needs primitive: psionic focus state (shield AC +1 while focused)",
    "feat|Complete_Psionic|FOCUSED SKILL USER": "needs primitive: psionic focus state (skill bonus while focused)",
    "feat|Complete_Adventurer|FORCE OF PERSONALITY": "needs primitive: save against a descriptor (Cha for Wis on Will saves against mind-affecting)",
    "feat|Expanded_Psionics_Handbook|FORCE OF WILL": "needs primitive: Will save substituted for Reflex or Fortitude against psionic effects only",
    "feat|Complete_Warrior|FORMATION EXPERT": "needs primitive: tactical-feat trigger sequence (formation with adjacent allies)",
    "feat|Tome_of_Magic|FORTIFIED STATE": _TRUE.format("recitation with total defense"),
    "feat|Complete_Champion|FRAGILE CONSTRUCT": _RESERVE + "; hardness and DR reduced by touch",
    "feat|Complete_Warrior|FREEZING THE LIFEBLOOD": "needs primitive: Stunning Fist use spent on paralysis for 1d4+1 rounds",
    "feat|Races_of_the_Dragon|FURIOUS INHALATION": "needs primitive: rage state and breath weapon use (+2d6 energy on bites)",
    "feat|SRD 3.5|Far Shot": "needs primitive: range increments",
    "feat|Complete_Scoundrel|Fortuitous Strike": "needs primitive: luck reroll of a damage roll or an attack roll",
    "feat|Complete_Psionic|GESTALT ANCHOR": "needs primitive: psionic focus state and host allies within 60 feet",
    "feat|Expanded_Psionics_Handbook|GHOST ATTACK": "needs primitive: psionic focus state; incorporeal miss chance",
    "feat|Complete_Warrior|GIANTBANE": "needs primitive: tactical-feat trigger sequence (foes two sizes larger)",
    "feat|Complete_Psionic|GITHYANKI CHARM": _GITH.format("psionic charm"),
    "feat|Complete_Psionic|GITHYANKI CONTROL": _GITH.format("control object"),
    "feat|Complete_Psionic|GITHYANKI DISMISSAL": _GITH.format("psionic dismissal"),
    "feat|Complete_Psionic|GITHYANKI ECTOFORM": _GITH.format("ectoplasmic form"),
    "feat|Complete_Psionic|GITHZERAI BURST": _GITH.format("burst"),
    "feat|Complete_Psionic|GITHZERAI FEEDBACK": _GITH.format("biofeedback"),
    "feat|Complete_Psionic|GITHZERAI LINK": _GITH.format("mindlink"),
    "feat|Tome_of_Battle|GLOOM RAZOR": "needs primitive: tactical-feat trigger sequence (Shadow Hand options)",
    "feat|Complete_Divine|GLORIOUS WEAPONS": "needs primitive: turn or rebuke attempt spent on aligned weapons (DR bypass ruling pending)",
    "feat|Races_of_the_Wild|GNOLL FEROCITY": "needs primitive: rage state (bite attack while raging)",
    "feat|Complete_Adventurer|GOAD": "needs primitive: forcing a foe's melee attacks onto you (Will save)",
    "feat|Dragon_Magic|GOLD DRAGON LINEAGE": _SLOT.format("a luck bonus on one save for allies within 30 feet"),
    "feat|Complete_Champion|GOOD DEVOTION": "needs primitive: allied aura (DR to allies) and DR bypass ruling",
    "feat|Complete_Warrior|GREATER KIAI SHOUT": "needs primitive: Kiai Shout use (panic for 2d6 rounds on a failed Will save)",
    "feat|Weapons_of_Legacy|GREATER LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|Expanded_Psionics_Handbook|GREATER MANYSHOT": "needs primitive: Manyshot (arrows split among targets)",
    "feat|Tome_of_Magic|GREATER PATH FOCUS": _TRUE.format("caster level and DC for one path"),
    "feat|Expanded_Psionics_Handbook|GREATER POWER SPECIALIZATION": "needs primitive: damage bonus on powers within 30 feet",
    "feat|Expanded_Psionics_Handbook|GREATER PSIONIC SHOT": "needs primitive: psionic focus spent on +4d6 ranged damage",
    "feat|Complete_Warrior|GREATER RESILIENCY": "needs primitive: raise an existing DR (bypass stacking; owner ruling pending)",
    "feat|Dragon_Magic|GREEN DRAGON LINEAGE": _SLOT.format("a penalty on a foe's next Will save"),
    "feat|Complete_Adventurer|GREEN EAR": "needs primitive: bardic music (mind-affecting music on plants)",
    "feat|Complete_Divine|GRIZZLY’S CLAWS": _WS.format("two claw attacks"),
    "feat|Complete_Scoundrel|Good Karma": "needs primitive: luck reroll spent to redirect an attack from an adjacent ally",
    "feat|SRD 3.5|Greater Two-Weapon Fighting": "needs primitive: two-weapon fighting (third off-hand attack at -10)",
    "feat|Complete_Scoundrel|Group Fake-Out": "needs primitive: feint against several foes",
    "feat|Complete_Psionic|HALF-GIANT STOMP": "needs primitive: racial psi-like ability (stomp, more uses a day)",
    "feat|Complete_Psionic|HALF-GIANT THUNDERER": "needs primitive: racial psi-like ability (stomp at character level)",
    "feat|Complete_Warrior|HAMMER’S EDGE": "needs primitive: two-weapon fighting (both weapons hit: Fort save or prone)",
    "feat|Complete_Mage|HASTY SPIRIT": "needs primitive: watchful spirit initiative reroll (extra move action)",
    "feat|Complete_Adventurer|HAWK’S VISION": _WS.format("Spot +8 and halved range penalties"),
    "feat|Complete_Champion|HEALING DEVOTION": "needs primitive: fast healing (1 + level/5 for 1 minute)",
    "feat|Magic_of_Incarnum|HEALING SOUL": _ESS.format("swift self-healing 2 hp per essentia"),
    "feat|Dragon_Magic|HEART OF DRAGONS": "needs primitive: ceremony buffs set before the fight (draconic feat count)",
    "feat|Magic_of_Incarnum|HEART OF INCARNUM": _ESS.format("hit points equal to the essentia pool"),
    "feat|Races_of_the_Dragon|HEAVYWEIGHT WINGS": "needs primitive: armor and load limits on flight",
    "feat|Complete_Arcane|HEIGHTEN SPELL-LIKE ABILITY": "needs primitive: metamagic on spell-like abilities",
    "feat|Expanded_Psionics_Handbook|HIDDEN TALENT": "needs primitive: psionic character from a feat (2 power points, a 1st-level power)",
    "feat|Complete_Warrior|HIGH SWORD LOW AXE": "needs primitive: two-weapon fighting (both weapons hit: free trip)",
    "feat|Complete_Warrior|HOLD THE LINE": "needs primitive: attack of opportunity against a charging foe",
    "feat|Complete_Champion|HOLY POTENCY": "needs primitive: tactical-feat trigger sequence (cure or inflict spell after turning)",
    "feat|Complete_Champion|HOLY WARRIOR": _RESERVE + "; weapon damage bonus while a War spell is available",
    "feat|Expanded_Psionics_Handbook|HOSTILE MIND": "needs primitive: damage to a manifester of telepathy powers (Will save)",
    "feat|Complete_Psionic|HOSTILE MIND, IMPROVED": "needs primitive: damage to a manifester of telepathy powers (Will save)",
    "feat|Complete_Mage|HURRICANE BREATH": _RESERVE + "; ranged bull rush",
    "feat|Complete_Scoundrel|Head Shot": _AMBUSH.format("confusion for 1 round"),
    "feat|Complete_Scoundrel|Healer’s Luck": "needs primitive: luck reroll of a healing roll",
    "feat|Complete_Scoundrel|Healing Hands": "needs primitive: stabilizing a dying creature (Heal check)",
    "feat|Complete_Champion|Healing Hymn": "needs primitive: bardic music (bonus on allies' healing spells)",
    "feat|Complete_Scoundrel|Hidden Blade": "needs primitive: concealed weapon (Sleight of Hand) and flat-footed first attack",
    "feat|Complete_Champion|Holy Stalker": "needs primitive: sneak attack dice as positive energy against undead",
    "feat|Complete_Champion|Holy Strike": "needs primitive: extra damage dice against evil foes only (DR bypass ruling pending)",
    "feat|Complete_Divine|Holy Strike": _DR,
    "feat|Complete_Psionic|House Celare have the Wild Talent": "source: row is a fragment of the House Celare sidebar, not a whole feat",
    "feat|Complete_Champion|Hymn of Fortification": "needs primitive: bardic music (protection from evil on one ally)",
    "feat|Complete_Psionic|ILLITHID BLAST": "needs primitive: psionic focus spent on a stun cone (1d4 rounds; power points unstated)",
    "feat|Complete_Psionic|ILLITHID ENTHUSIAST": "needs primitive: next-check skill bonus after a compulsion power",
    "feat|Complete_Psionic|ILLITHID EXTRACTION": "needs primitive: grapple with tentacles (Intelligence damage)",
    "feat|Complete_Psionic|ILLITHID GRAPPLE": "needs primitive: natural tentacle attack with improved grab",
    "feat|Complete_Psionic|ILLITHID HERITAGE": "needs primitive: save bonus against a descriptor (spells and powers; scales with illithid feats)",
    "feat|Complete_Champion|IMBUED HEALING": "needs primitive: domain carrier effects on healing spells",
    "feat|PHB2|IMBUED SUMMONING": "needs primitive: companion or summoned creature (touch spell on the summons)",
    "feat|Complete_Warrior|IMPROVED COMBAT EXPERTISE": "needs primitive: Combat Expertise trade above 5",
    "feat|Complete_Adventurer|IMPROVED DIVERSION": "needs primitive: hiding in combat (Bluff diversion as a move action)",
    "feat|Magic_of_Incarnum|IMPROVED ESSENTIA CAPACITY": _ESS.format("feat essentia capacity +1"),
    "feat|Complete_Adventurer|IMPROVED FLIGHT": "needs primitive: flight maneuverability classes",
    "feat|Races_of_the_Wild|IMPROVED FLIGHT": "needs primitive: flight maneuverability classes",
    "feat|Expanded_Psionics_Handbook|IMPROVED PSICRYSTAL": "needs primitive: psicrystal companion personalities",
    "feat|Magic_of_Incarnum|INCARNUM RESISTANCE": "needs primitive: save bonus against a descriptor (soulmeld effects)",
    "feat|Magic_of_Incarnum|INCARNUM SPELLSHAPING": _ESS.format("incarnum spells and 1 essentia"),
    "feat|Magic_of_Incarnum|INCARNUM-FORTIFIED BODY": "needs primitive: hit points per incarnum feat; massive damage save",
    "feat|Magic_of_Incarnum|INDIGO STRIKE": _ESS.format("damage bonus on sneak attack, skirmish or sudden strike"),
    "feat|PHB2|INDIRECT FIRE": "needs primitive: teamwork with allies (spotter halves cover, rerolls miss chance)",
    "feat|PHB2|INDOMITABLE SOUL": "needs primitive: save against a descriptor (best of 2d20 on Will saves against mind-affecting or fear)",
    "feat|PHB2|INFERNAL SORCERER EYES": _SLOT.format("seeing through magical darkness"),
    "feat|PHB2|INFERNAL SORCERER HERITAGE": "needs primitive: save bonus against a descriptor (fire, poison); caster level for summoning evil outsiders",
})


# ---------------------------------------------------------------- corpus pass 7
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 7): feats I
# to M. Six translate; the rest are no-combat verdicts or name the piece they
# need.
add("feat|Complete_Adventurer|INSIGHTFUL REFLEXES",
    dict(modifier("Insightful Reflexes", ("ref", "$swap")), params=["int_mod", "dex_mod"],
         derive={"swap": "int_mod - dex_mod"}, sample={"int_mod": 4, "dex_mod": 1},
         omits="the sheet's Reflex total already holds the Dexterity modifier: the rule swaps it"))
add("feat|Races_of_the_Dragon|KOBOLD ENDURANCE",
    modifier("Kobold Endurance", ("check.str", 4), ("check.con", 4),
             omits="the +4 on environment and suffocation saves, nonlethal Swim checks and "
                   "grapple escapes; sleeping in armor"))
add("feat|Dragon_Magic|INITIATE OF AASTERINIAN",
    dict(skills("Initiate of Aasterinian", 2, "bluff", "disguise", "sleight_of_hand",
                bonus="competence"),
         scope="condition: a spellscale (Races of the Dragon)",
         omits="the class skills it adds (a sheet total); the spells it adds to the cleric list"))
add("feat|Dragon_Magic|INITIATE OF GARYX",
    meta("empower", 0, cost={"codex.initiate_of_garyx": 1}, pools=pool("codex.initiate_of_garyx"),
         omits="fire spells only, of a level up to one-third caster level (a sheet check); "
               "the spells it adds to the cleric list"))
add("feat|Complete_Arcane|MAXIMIZE SPELL-LIKE ABILITY",
    meta("maximize", 0, cost={"codex.maximize_sla": 1}, pools=pool("codex.maximize_sla", 3),
         omits="one chosen spell-like ability, spell level up to half caster level minus 2, "
               "within its own use limit (sheet checks)"))
add("feat|Complete_Champion|MAGIC DEVOTION",
    dict(kind="activated",
         rule=dict(time="main", cost={"codex.magic_devotion": 1},
                   effects=[dict(op="profile", accuracy="$ranged_touch_attack", dice="$bolt_dice",
                                 touch=True, ranged=True, max_range="$bolt_range", fury=False)]),
         params=["character_level", "ranged_touch_attack"],
         derive={"bolt_count": "character_level // 2",
                 "bolt_range": "30 + 5 * (character_level // 2)"},
         dice={"bolt_dice": ["bolt_count", 6]},
         sample={"character_level": 8, "ranged_touch_attack": 7},
         pools=pool("codex.magic_devotion"),
         omits="the energy type is not stated: untyped damage; extra uses from more picks "
               "or from turn or rebuke uses"))

_SKIP = "needs primitive: combat maneuver modifier ({})"
G.update({
    # no fight effect
    "feat|Dragon_Magic|INITIATE OF ASTILABOR": NO_FIGHT.format("class skills and cleric spells, chosen when the sheet is built"),
    "feat|SRD 3.5|Improved Familiar": NO_FIGHT.format("familiar choices, chosen when the sheet is built"),
    "feat|Complete_Scoundrel|Improved Familiar": NO_FIGHT.format("familiar choices, chosen when the sheet is built"),
    "feat|Complete_Adventurer|JACK OF ALL TRADES": NO_FIGHT.format("untrained skill use, a sheet total"),
    "feat|Races_of_the_Wild|KILLOREN ANCIENT": NO_FIGHT.format("a 10-minute Knowledge check"),
    "feat|PHB2|LEAP OF THE HEAVENS": NO_FIGHT.format("Jump checks"),
    "feat|Races_of_the_Wild|LIGHTFEET": NO_FIGHT.format("tracking DC and Move Silently terrain penalties"),
    "feat|SRD 3.5|Leadership": NO_FIGHT.format("cohort and followers"),
    "feat|Complete_Scoundrel|Leaping Climber": NO_FIGHT.format("climbing distance"),
    "feat|Complete_Adventurer|Legendary Climber": NO_FIGHT.format("climbing penalties"),
    "feat|Complete_Adventurer|Legendary Tracker": NO_FIGHT.format("tracking surfaces"),
    "feat|Complete_Scoundrel|Lucky Break": NO_FIGHT.format("Strength checks to break items"),
    "feat|Complete_Scoundrel|Lucky Catch": NO_FIGHT.format("Balance, Climb and Jump rerolls"),
    "feat|Complete_Scoundrel|Lucky Fingers": NO_FIGHT.format("Disable Device, Open Lock and Sleight of Hand rerolls"),
    "feat|PHB2|MASTER MANIPULATOR": NO_FIGHT.format("Diplomacy uses that do not function in combat"),
    "feat|Complete_Mage|MASTER OF UNDEATH": NO_FIGHT.format("control of created undead over days"),
    "feat|Expanded_Psionics_Handbook|MIND OVER BODY": NO_FIGHT.format("daily ability damage healing"),
    # needs a piece the engine lacks
    "feat|PHB2|INFERNAL SORCERER RESISTANCE": "needs primitive: energy resistance (acid and cold, 1 per infernal sorcerer heritage feat)",
    "feat|Dragon_Magic|INITIATE OF BAHAMUT": "needs primitive: smite evil (cleric level as paladin level, 1/day)",
    "feat|Dragon_Magic|INITIATE OF FALAZURE": "needs primitive: healing bonus on inflict spells cast on undead",
    "feat|Dragon_Magic|INITIATE OF HLAL": "needs primitive: grapple-escape and Escape Artist bonus (caster level, 3/day); extra bardic music use",
    "feat|Dragon_Magic|INITIATE OF IO": "needs primitive: save bonus against effects of a creature type (dragons)",
    "feat|Dragon_Magic|INITIATE OF TAMARA": "needs primitive: healing bonus on cure spells cast on good-aligned creatures",
    "feat|Dragon_Magic|INITIATE OF TIAMAT": "needs primitive: melee damage dice against a shaken, frightened or panicked foe",
    "feat|Complete_Arcane|INNATE SPELL": "needs primitive: a spell made an at-will spell-like ability (slot eight levels higher spent)",
    "feat|Expanded_Psionics_Handbook|INQUISITOR": "needs primitive: psionic focus spent on one Sense Motive check",
    "feat|Complete_Mage|INSIGHTFUL DIVINATION": "needs primitive: trigger on casting a divination spell (initiative and next-save bonus)",
    "feat|Complete_Warrior|INSTANTANEOUS RAGE": "needs primitive: rage state (entered as an immediate reaction)",
    "feat|Complete_Psionic|INSTINCTIVE CONSUMMATOR": "needs primitive: psionic focus spent on auto-confirming a critical threat",
    "feat|Complete_Warrior|INTIMIDATING RAGE": "needs primitive: rage state; shaken condition from a free demoralize",
    "feat|PHB2|INTIMIDATING STRIKE": "needs primitive: shaken condition from an Intimidate check after a hit (attack traded for the bonus)",
    "feat|Complete_Psionic|INVEST ARMOR": "needs primitive: reaction on being targeted, before the attack roll (psionic focus spent on +3 armor)",
    "feat|Complete_Mage|INVISIBLE NEEDLE": _RESERVE + "; force dart 1d4 per spell level",
    "feat|Complete_Adventurer|IRONSKIN CHANT": "needs primitive: bardic music uses; source: the DR value is OCR-damaged",
    "feat|Complete_Scoundrel|Impeding Attack": "needs primitive: sneak attack dice traded for Strength and Dexterity check penalties",
    "feat|SRD 3.5|Improved Bull Rush": _SKIP.format("bull rush +4, no attack of opportunity"),
    "feat|Complete_Arcane|Improved Combat Casting": "needs primitive: Concentration bonus only when casting defensively or grappled",
    "feat|Complete_Psionic|Improved Combat Manifestation": "needs primitive: Concentration bonus only when manifesting defensively or grappled",
    "feat|SRD 3.5|Improved Critical": "needs primitive: threat range modifier (doubles the chosen weapon's range)",
    "feat|SRD 3.5|Improved Disarm": _SKIP.format("disarm +4, no attack of opportunity or counter-disarm"),
    "feat|SRD 3.5|Improved Feint": "needs primitive: feint as a move action",
    "feat|SRD 3.5|Improved Grapple": _SKIP.format("grapple +4, no attack of opportunity"),
    "feat|Expanded_Psionics_Handbook|Improved Metapsionics": "needs primitive: metapsionic power point cost reduction",
    "feat|Complete_Psionic|Improved Overchannel": "needs primitive: manifester level raised at a damage cost",
    "feat|SRD 3.5|Improved Overrun": _SKIP.format("overrun +4, target cannot avoid"),
    "feat|SRD 3.5|Improved Precise Shot": "needs primitive: ranged attacks ignoring cover and concealment short of total",
    "feat|SRD 3.5|Improved Shield Bash": "needs primitive: shield bash keeping the shield's AC bonus",
    "feat|Complete_Scoundrel|Improved Skirmish": "needs primitive: skirmish damage and AC after moving 20 feet",
    "feat|Complete_Adventurer|Improved Sudden Strike": "needs primitive: sudden strike dice (+1d6)",
    "feat|SRD 3.5|Improved Sunder": _SKIP.format("sunder +4, no attack of opportunity"),
    "feat|SRD 3.5|Improved Trip": _SKIP.format("trip +4 and a follow-up attack"),
    "feat|SRD 3.5|Improved Turning": "needs primitive: turn or rebuke level +1",
    "feat|SRD 3.5|Improved Two-Weapon Fighting": "needs primitive: two-weapon fighting (second off-hand attack)",
    "feat|SRD 3.5|Improved Unarmed Strike": "needs primitive: unarmed strikes provoking attacks of opportunity; lethal or nonlethal choice",
    "feat|Complete_Psionic|Incendar have the Wild Talent (Incen-": "source: sidebar fragment (Talaire house wild talents), not a feat row",
    "feat|Complete_Warrior|KARMIC STRIKE": "needs primitive: attack of opportunity on being hit in melee (-4 AC stance)",
    "feat|PHB2|KEEN-EARED SCOUT": "needs primitive: Listen checks to pinpoint invisible creatures",
    "feat|PHB2|KI BLAST": "needs primitive: Stunning Fist uses spent on a ranged touch force orb",
    "feat|Complete_Warrior|KIAI SHOUT": "needs primitive: shaken condition (30-foot shout, Will negates, 3/day)",
    "feat|Races_of_the_Wild|KILLOREN DESTROYER": "needs primitive: killoren aspect state; smite with a daze rider",
    "feat|Races_of_the_Wild|KILLOREN HUNTER": "needs primitive: killoren aspect state; pinpointing unseen creatures",
    "feat|Complete_Psionic|KNOCKDOWN POWER": "needs primitive: prone rider on a failed Reflex save (metapsionic)",
    "feat|Races_of_the_Dragon|KOBOLD FOE STRIKE": "needs primitive: damage dice against dwarves, fey and gnomes when flanked or flat-footed",
    "feat|PHB2|Knowledge (arcana)": "needs primitive: caster level for one chosen spell; metamagic slot reduction (row title is OCR damage: Arcane Thesis)",
    "feat|Complete_Mage|Knowledge (arcana) 1": "source: alternative class feature fragment (spell reflection), not a feat row",
    "feat|Complete_Mage|Knowledge skill. Since": "source: alternative class feature fragment (Arcane Hunter, Arcane Stunt), not a feat row",
    "feat|Complete_Adventurer|LEAP ATTACK": "needs primitive: charge with a jump (Power Attack damage doubled)",
    "feat|Weapons_of_Legacy|LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|Weapons_of_Legacy|LEGACY FOCUS": "needs primitive: weapon-of-legacy item",
    "feat|Weapons_of_Legacy|LESSER LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|Weapons_of_Legacy|MASTER LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|PHB2|LIKE A ROCK": "needs primitive: teamwork with allies (stability against bull rush and trip)",
    "feat|Tome_of_Magic|LINE OF SHADOW": _TRUE.format("mysteries without line of effect"),
    "feat|Dragon_Magic|LINEAGE": _SLOT.format("a 20-foot slow burst (Fortitude negates)"),
    "feat|Complete_Adventurer|LINGERING SONG": "needs primitive: bardic music",
    "feat|Complete_Psionic|LINKED POWER": "needs primitive: a power held to go off the next round",
    "feat|Complete_Divine|LION’S POUNCE": "needs primitive: wild shape use spent on a full attack after a charge",
    "feat|Complete_Arcane|LORD OF THE UTTERCOLD": "needs primitive: damage split between cold and negative energy",
    "feat|Complete_Psionic|LURK AUGMENT, RANGED": "needs primitive: lurk augments",
    "feat|PHB2|LURKING FAMILIAR": "needs primitive: companion or summoned creature (familiar hiding in your square)",
    "feat|Complete_Adventurer|LYRIC SPELL": "needs primitive: bardic music uses spent on spells",
    "feat|Complete_Adventurer|Legendary Acrobat": "needs primitive: accelerated tumbling and balancing",
    "feat|Complete_Warrior|Legendary Rider": "needs primitive: mounted combat",
    "feat|Complete_Scoundrel|Lucky Start": "needs primitive: initiative reroll",
    "feat|PHB2|MAD FOAM RAGER": "needs primitive: rage state; delaying an attack's effect to the end of the next turn",
    "feat|Complete_Psionic|MAENAD DEAFENING SCREAM": "needs primitive: maenad energy ray; deafened condition",
    "feat|Complete_Psionic|MAENAD FURY": "needs primitive: maenad outburst racial trait",
    "feat|Complete_Psionic|MAENAD SCREAM": "needs primitive: maenad energy ray psi-like ability",
    "feat|Complete_Mage|MAGIC DEVICE ATTUNEMENT": "needs primitive: Use Magic Device activation checks",
    "feat|Complete_Mage|MAGIC DISRUPTION": _RESERVE + "; Concentration check forced on a caster",
    "feat|Races_of_the_Wild|MAGIC OF THE LAND": "needs primitive: natural-setting condition; healing rider on spells",
    "feat|Complete_Mage|MAGIC SENSITIVE": _RESERVE + "; detect magic",
    "feat|Complete_Psionic|MANTLE FOCUS": "needs primitive: save DC by psionic mantle",
    "feat|Tome_of_Battle|MARTIAL STUDY": "needs primitive: martial maneuvers",
    "feat|Tome_of_Battle|MARTTAL STANCE": "needs primitive: martial stance state",
    "feat|Tome_of_Magic|MAXIMIZE MYSTERY": _TRUE.format("maximized mystery"),
    "feat|Complete_Psionic|MENTAL JUGGERNAUT": "needs primitive: psionic focus state; saves against daze and stun",
    "feat|Expanded_Psionics_Handbook|MENTAL LEAP": "needs primitive: psionic focus spent on one Jump check",
    "feat|Complete_Mage|METAMAGIC SCHOOL FOCUS": "needs primitive: metamagic slot cost reduction",
    "feat|Complete_Mage|METAMAGIC SPELL TRIGGER": "needs primitive: metamagic on wand and staff charges",
    "feat|Complete_Mage|METAMAGIC VIGOR": "needs primitive: tactical-feat trigger sequence (metamagic in consecutive rounds)",
    "feat|Expanded_Psionics_Handbook|METAMORPHIC TRANSFER": "needs primitive: supernatural abilities of an assumed form",
    "feat|Complete_Psionic|METAPOWER": "needs primitive: metapsionic power point cost reduction",
    "feat|Magic_of_Incarnum|MIDNIGHT METAMAGIC": "needs primitive: essentia investment",
    "feat|Complete_Psionic|MIND CLEAVE": "needs primitive: soulknife psychic strike charged on felling a foe",
    "feat|Complete_Psionic|MIND STRIKE, SWIFT": "needs primitive: soulknife psychic strike",
    "feat|Complete_Mage|MINOR SHAPESHIFT": _RESERVE + "; chosen polymorph benefit",
    "feat|Complete_Champion|MITIGATE SUFFERING": _RESERVE + "; temporary ability points",
    "feat|Complete_Warrior|MONKEY GRIP": "needs primitive: weapon size categories",
    "feat|Complete_Mage|MYSTIC BACKLASH": _RESERVE + "; damage to a target each time it casts",
    "feat|Complete_Divine|Magical Beast Wild Shape": "needs primitive: wild shape",
})


# ---------------------------------------------------------------- corpus pass 8
# Rows read in the corpus-translator pass (lane dnd35_feat, batch 8): feats M
# to R. Three translate; the rest are no-combat verdicts or name the piece they
# need.
add("feat|Complete_Scoundrel|Menacing Demeanor",
    skills("Menacing Demeanor", 4, "intimidate"))
add("feat|Complete_Champion|PLANT DEVOTION",
    dict(kind="activated",
         rule=dict(time="swift", cost={"codex.plant_devotion": 1},
                   effects=mods("Plant Devotion", ("ac", 2), until="end", turns=10)),
         pools=pool("codex.plant_devotion"),
         omits="an immediate action, taken as a swift one on your turn; the fortification "
               "against critical hits and sneak attacks"))
add("feat|PHB2|RANGED WEAPON MASTERY",
    weapon("Ranged Weapon Mastery", ("accuracy", 2), ("bonus", 2),
           omits="every ranged weapon of the chosen damage type, not one weapon; "
                 "the +20 feet of range increment"))

_FAITH = "needs primitive: faith points ({})"
_LUCKY = "needs primitive: luck reroll spent on {}"
_CHAKRA = "needs primitive: soulmeld or magic item bound to a chakra ({})"
G.update({
    # no fight effect
    "feat|Complete_Adventurer|OBSCURE LORE": NO_FIGHT.format("bardic knowledge checks"),
    "feat|Complete_Arcane|NIGHT HAUNT": NO_FIGHT.format("dancing lights, prestidigitation and unseen servant 1/day"),
    "feat|Complete_Adventurer|OPEN MINDED": NO_FIGHT.format("skill points spent when the sheet is built"),
    "feat|Expanded_Psionics_Handbook|OPEN MINDED": NO_FIGHT.format("skill points spent when the sheet is built"),
    "feat|Complete_Scoundrel|Opening Tap": NO_FIGHT.format("Open Lock checks"),
    "feat|Races_of_the_Dragon|OPTIONS": "source: OCR fragment (end of Dragon Trainer and the feat summary table), not a feat row",
    "feat|Complete_Scoundrel|Point It Out": NO_FIGHT.format("a Spot check shared with an ally"),
    "feat|Expanded_Psionics_Handbook|Power Knowledge": NO_FIGHT.format("powers known, chosen when the sheet is built"),
    "feat|Complete_Scoundrel|Quick Swimmer": NO_FIGHT.format("swimming distance"),
    "feat|Expanded_Psionics_Handbook|RAPID METABOLISM": NO_FIGHT.format("daily natural healing"),
    # source fragments
    "feat|Complete_Psionic|Many houses distrust House Cogi-": "source: sidebar fragment (Talaire house wild talents), not a feat row",
    "feat|Complete_Psionic|OPTIONS": "source: sidebar fragment (Talaire house wild talents), not a feat row",
    "feat|Complete_Champion|OPTIONS": "source: alternative class feature fragment (positive energy healing pool), not a feat row",
    "feat|Complete_Mage|OPTIONS": "source: alternative class feature fragment (Perform for Concentration while using bardic music), not a feat row",
    "feat|Complete_Warrior|Mounted Combat. When you are": "source: column-interleaved OCR fragment (Improved Two-Weapon Defense, Improved Mounted Archery), not a feat row",
    # needs a piece the engine lacks
    "feat|Complete_Scoundrel|Magical Fortune": _LUCKY.format("spell damage and caster level check rerolls"),
    "feat|Complete_Scoundrel|Make Your Own Luck": _LUCKY.format("a skill check reroll"),
    "feat|Complete_Scoundrel|Miser’s Fortune": _LUCKY.format("an opponent's sunder reroll; saving throws of items"),
    "feat|Complete_Scoundrel|Psychic Luck": _LUCKY.format("power damage and manifester level check rerolls"),
    "feat|SRD 3.5|Manyshot": "needs primitive: several arrows on one attack roll (standard action, -4 and worse)",
    "feat|Complete_Scoundrel|Martial Stalker": "needs primitive: ninja ki pool and class AC bonus (fighter levels stacking)",
    "feat|Complete_Arcane|Master Staff": "needs primitive: staff charges (a spell slot spent in place of a charge)",
    "feat|Complete_Scoundrel|Merciful Strike": _AMBUSH.format("nonlethal sneak attack damage"),
    "feat|Complete_Scoundrel|Mind Drain": _AMBUSH.format("power point drain"),
    "feat|Complete_Scoundrel|Persistent Attacker": _AMBUSH.format("a sneak attack on the next turn's first attack"),
    "feat|SRD 3.5|Mobility": "needs primitive: AC against attacks of opportunity provoked by movement",
    "feat|Complete_Scoundrel|Mosquito’s Bite": "needs primitive: a hit the target perceives as a miss until your next turn",
    "feat|SRD 3.5|Mounted Archery": "needs primitive: mounted combat (ranged penalties while mounted)",
    "feat|SRD 3.5|Mounted Combat": "needs primitive: mounted combat (Ride check to negate a hit on the mount)",
    "feat|Expanded_Psionics_Handbook|NARROW MIND": "needs primitive: Concentration bonus only when regaining psionic focus",
    "feat|Complete_Adventurer|NATURAL BOND": "needs primitive: companion or summoned creature (animal companion +3 effective druid level)",
    "feat|Complete_Arcane|OBTAIN FAMILIAR": "needs primitive: companion or summoned creature (familiar)",
    "feat|Expanded_Psionics_Handbook|NAVOIDABLE STRIKE": "needs primitive: psionic focus spent to resolve an unarmed or natural attack as a touch attack",
    "feat|Complete_Arcane|NECROPOLIS BORN": _SLA.format("cause fear, ghost sound, touch of fatigue"),
    "feat|Complete_Warrior|NET AND TRIDENT": "needs primitive: net throw (opposed Strength control) followed by a 5-foot step and full attack",
    "feat|Tome_of_Magic|NOCTURNAL CASTER": "needs primitive: time-of-day condition (save DC +1 at night)",
    "feat|Complete_Arcane|NONLETHAL SUBSTITUTION": "needs primitive: metamagic turning energy damage nonlethal",
    "feat|SRD 3.5|Natural Spell": _WILD + " (casting while wild shaped)",
    "feat|Complete_Scoundrel|Never Outnumbered": "needs primitive: demoralize (Intimidate to shake) every enemy within 10 feet",
    "feat|Complete_Scoundrel|Nimble Charge": "needs primitive: difficult surfaces (charging without a Balance check)",
    "feat|Complete_Scoundrel|Nimble Stand": "needs primitive: standing from prone without provoking attacks of opportunity",
    "feat|Complete_Divine|OAKEN RESILIENCE": _WS.format("immunity to crits, poison, sleep, paralysis, stun; +8 vs bull rush, trip"),
    "feat|Tome_of_Magic|OBSCURE PERSONAL TRUENAME": _TRUE.format("personal truename DC +4"),
    "feat|Tome_of_Magic|PERSONAL TRUENAME BACKLASH": _TRUE.format("1d6 per HD to one failing to speak your truename"),
    "feat|Tome_of_Magic|PERFECTED MAP": _TRUE.format("a Perfected Map utterance"),
    "feat|Tome_of_Magic|PATH FOCUS": _TRUE.format("caster level and DC for one path"),
    "feat|Tome_of_Magic|PRACTICED BINDER": _TRUE.format("a second vestige power"),
    "feat|Tome_of_Magic|QUICKEN MYSTERY": _TRUE.format("quickened mystery"),
    "feat|Tome_of_Magic|QUICKEN UTTERANCE": _TRUE.format("quickened utterance, Truespeak DC +20"),
    "feat|Tome_of_Magic|RAPID PACT MAKING": _TRUE.format("binding a vestige as a full-round action"),
    "feat|Tome_of_Magic|RAPID RECOVERY": _TRUE.format("vestige abilities every 4 rounds"),
    "feat|Magic_of_Incarnum|OPEN GREATER CHAKRA": _CHAKRA.format("throat or waist; the chosen chakra's +1 insight bonus"),
    "feat|Magic_of_Incarnum|OPEN HEART CHAKRA": _CHAKRA.format("heart; hit points equal to half Hit Dice"),
    "feat|Magic_of_Incarnum|OPEN LEAST CHAKRA": _CHAKRA.format("crown, feet or hands; the chosen chakra's +1 insight bonus"),
    "feat|Magic_of_Incarnum|OPEN LESSER CHAKRA": _CHAKRA.format("arms, brow or shoulders; the chosen chakra's insight bonus"),
    "feat|Magic_of_Incarnum|OPEN SOUL CHAKRA": _CHAKRA.format("soul; +2 damage against creatures of an opposed alignment"),
    "feat|Expanded_Psionics_Handbook|OPPORTUNITY POWER": "needs primitive: touch power manifested with an attack of opportunity",
    "feat|Expanded_Psionics_Handbook|OVERCHANNEL": "needs primitive: manifester level raised at a damage cost",
    "feat|Complete_Psionic|PACIFIST": "needs primitive: host psi-like abilities (deaden blow or entangling ectoplasm, 1/day)",
    "feat|Complete_Warrior|PAIN TOUCH": "needs primitive: monk stunning attack (nauseated for a round after the stun)",
    "feat|Complete_Warrior|RAPID STUNNING": "needs primitive: monk stunning attack (two a round)",
    "feat|Complete_Psionic|PARAELEMENTAL POWER": "needs primitive: paraelemental rider on energy powers (psionic focus spent)",
    "feat|PHB2|PENETRATING SHOT": "needs primitive: line-shaped ranged attack (a roll per creature in a 60-foot line)",
    "feat|Complete_Arcane|PERSISTENT SPELL": "needs primitive: pre-fight spell durations (24-hour persistent spell)",
    "feat|Complete_Mage|PIERCING EVOCATION": "needs primitive: energy damage made untyped (10 points past resistance and immunity)",
    "feat|Complete_Warrior|PIN SHIELD": "needs primitive: two-weapon fighting; foe's shield bonus denied for the round",
    "feat|Races_of_the_Wild|PLUNGING SHOT": _DR + "; +1d6 on a target 30 feet lower",
    "feat|Weapons_of_Legacy|Plunging Shot": _DR + "; +1d6 on a target 30 feet lower",
    "feat|Expanded_Psionics_Handbook|POWER SPECIALIZATION": "needs primitive: damage bonus on ray and ranged touch powers only",
    "feat|Complete_Adventurer|POWER THROW": "needs primitive: Power Attack trade on thrown weapons",
    "feat|Tome_of_Magic|POWERFUL CHARGE": _DR + "; extra dice by size on a charge",
    "feat|Races_of_the_Dragon|PRACTICAL METAMAGIC": "needs primitive: metamagic slot cost reduction",
    "feat|Complete_Psionic|PRACTICED MANIFESTER": "needs primitive: manifester level modifier (+4, capped at Hit Dice)",
    "feat|Complete_Arcane|PRACTICED SPELLCASTER": "needs primitive: caster level modifier (+4, capped at Hit Dice)",
    "feat|Complete_Divine|PRACTICED SPELLCASTER": "needs primitive: caster level modifier (+4, capped at Hit Dice)",
    "feat|Complete_Psionic|PRIVILEGED ENERGY": "needs primitive: +1 damage per die on powers of one energy type",
    "feat|PHB2|PROFANE AURA": _TURN.format("a 60-foot mist emanation giving everyone in it concealment"),
    "feat|Complete_Warrior|PRONE ATTACK": "needs primitive: prone condition (attacking while prone)",
    "feat|Complete_Champion|PROTECTIVE WARD": _RESERVE + "; AC bonus to you or an ally",
    "feat|Expanded_Psionics_Handbook|PSICRYSTAL CONTAINMENT": "needs primitive: a second psionic focus held in a psicrystal",
    "feat|Expanded_Psionics_Handbook|PSIONIC BODY": "needs primitive: hit point modifier (2 per psionic feat)",
    "feat|Expanded_Psionics_Handbook|PSIONIC CHARGE": "needs primitive: charge path with a turn",
    "feat|Expanded_Psionics_Handbook|PSIONIC DODGE": "needs primitive: modifier while psionically focused (+1 dodge AC)",
    "feat|Expanded_Psionics_Handbook|PSIONIC FIST": _DR + "; focus spent: +2d6 unarmed",
    "feat|Expanded_Psionics_Handbook|PSIONIC SHOT": _DR + "; focus spent: +2d6 ranged",
    "feat|Expanded_Psionics_Handbook|PSIONIC WEAPON": _DR + "; focus spent: +2d6 melee",
    "feat|Expanded_Psionics_Handbook|PSIONIC HOLE": "needs primitive: psionic focus lost on striking you; extra power point cost on powers targeting you",
    "feat|Expanded_Psionics_Handbook|PSIONIC MEDITATION": "needs primitive: psionic focus regained as a move action",
    "feat|Expanded_Psionics_Handbook|PSIONIC TALENT": "needs primitive: power point pool increase (+2)",
    "feat|Magic_of_Incarnum|PSYCARNUM BLADE": _ESS.format("mind blade damage, psionic focus spent"),
    "feat|Magic_of_Incarnum|PSYCARNUM CRYSTAL": _ESS.format("a bonus essentia point"),
    "feat|Magic_of_Incarnum|PSYCARNUM INFUSION": _ESS.format("a receptacle at full capacity, psionic focus spent"),
    "feat|Magic_of_Incarnum|RAPID MELDSHAPING": _ESS.format("reshaping a soulmeld"),
    "feat|Tome_of_Battle|PSYCHIG RENEWAL": "needs primitive: martial maneuvers (recovery by psionic focus and power points)",
    "feat|Complete_Warrior|Perfect Two-Weapon Fighting": "needs primitive: two-weapon fighting (as many off-hand attacks as primary)",
    "feat|Complete_Divine|Pious Defense": _FAITH.format("half damage when reduced to 0 hit points"),
    "feat|Complete_Divine|Pious Soul": _FAITH.format("+1d6 on an attack, save or check"),
    "feat|Complete_Divine|Pious Spelisurge": _FAITH.format("+1d6 on a spell's save DC or caster level"),
    "feat|Complete_Divine|Positive Energy Aura": "needs primitive: automatic turning of undead within 15 feet",
    "feat|Complete_Champion|Prayerful Meditation": "needs primitive: save bonus against spells from creatures of an alignment",
    "feat|Expanded_Psionics_Handbook|Psicrystal Power": "needs primitive: companion or summoned creature (psicrystal manifesting a power)",
    "feat|Complete_Scoundrel|Psithief": "needs primitive: spellthief steal spell (power points)",
    "feat|Weapons_of_Legacy|QUICKEN LEGACY": "needs primitive: weapon-of-legacy item",
    "feat|Complete_Divine|QUICKEN TURNING": "needs primitive: turn or rebuke undead (as a free action)",
    "feat|SRD 3.5|Quick Draw": "needs primitive: weapon drawing actions; thrown weapons at the full attack rate",
    "feat|Complete_Scoundrel|Quick Escape": "needs primitive: grapple escape by Escape Artist as a swift action",
    "feat|Complete_Warrior|RANGED DISARM": _SKIP.format("disarm with a ranged weapon within 30 feet"),
    "feat|Complete_Warrior|RANGED PIN": "needs primitive: ranged grapple (pinning a foe to a surface)",
    "feat|Complete_Warrior|RANGED SUNDER": _SKIP.format("sunder with a ranged weapon within 30 feet"),
    "feat|Complete_Mage|RANGED RECALL": "needs primitive: reroll of a missed ranged spell attack (-5, 3/day)",
    "feat|Complete_Arcane|RANGED SPELL SPECIALIZATION": "needs primitive: damage bonus on ranged touch spells within 30 feet",
    "feat|Tome_of_Battle|RAPID ASSAULT": _DR + "; +1d6 in round one",
    "feat|Complete_Mage|RAPID METAMAGIC": "needs primitive: full-round casting time of spontaneous metamagic (removed by the feat)",
    "feat|Complete_Divine|RAPID SPELL": "needs primitive: metamagic casting time reduction",
    "feat|Complete_Warrior|RAPTOR SCHOOL": "needs primitive: tactical-feat trigger sequence (Raptor School maneuvers)",
})
