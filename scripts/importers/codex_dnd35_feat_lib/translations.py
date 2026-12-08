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
    modifier("Word Given Form", ("phase", 50), scope="duel",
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


# ---------------------------------------------------------------- hand gaps
# Rows read and judged not to convert, with the specific missing piece.
G = {
    "feat|Complete_Champion|EVIL DEVOTION": "needs primitive: allied aura (DR to allies) and DR bypass ruling",
    "feat|Complete_Champion|GOOD DEVOTION": "needs primitive: allied aura (DR to allies) and DR bypass ruling",
    "feat|Complete_Mage|FEY SKIN": "needs primitive: DR bypass (cold iron; owner ruling pending)",
    "feat|Complete_Mage|TOUGHENING TRANSMUTATION": "needs primitive: trigger on casting a spell",
    "feat|Complete_Warrior|GREATER RESILIENCY": "needs primitive: raise an existing DR (bypass stacking; owner ruling pending)",
    "feat|Dragon_Magic|DRACONIC ARMOR": "needs primitive: trigger on casting a spell",
    "feat|Expanded_Psionics_Handbook|MENTAL RESISTANCE": "needs primitive: DR against psionic attacks only",
    "feat|PHB2|TWO-WEAPON REND": "needs primitive: two-weapon fighting",
    "feat|PHB2|WATER SPLITTING STONE": "needs primitive: DR bypass (owner ruling pending)",
    "feat|SRD 3.5|Improved Initiative": "needs primitive: initiative modifier",
    "feat|SRD 3.5|Toughness": "needs primitive: hit point modifier",
    "epic_feat|Epic Level Handbook|Epic Toughness": "needs primitive: hit point modifier",
    "feat|Complete_Warrior|Epic Toughness": "needs primitive: hit point modifier",
    "epic_feat|Epic Level Handbook|Superior Initiative": "needs primitive: initiative modifier",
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
