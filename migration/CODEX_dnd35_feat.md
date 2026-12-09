# Codex 3.5 feats and epic feats

`scripts/importers/codex_dnd35_feat.py` makes the owner's Codex feat rows
(families `feat`, 1,244 rows, and `epic_feat`, 154 rows) executable in fights.

## How it works

Each row's full text in the private export was read and translated into a
`scripts/abilities.py` rule by hand (`codex_dnd35_feat_lib/translations.py`).
`codex_dnd35_feat_lib/build.py` stamps every row with the sha256 of its text,
parses the prerequisite line into machine-checkable prerequisites, and writes
`scripts/importers/data/codex_dnd35_feat/rules.json`. Rows without a
translation get a gap: a hand verdict where one was made, otherwise a keyword
classification naming the engine piece the row would need. The table holds no
source text.

    python -m scripts.importers.codex_dnd35_feat_lib.build PATH/engine_data.json

A row counts as converted only when its rule validates in abilities.py; the
test compiles every converted row onto a real sheet and runs each one in
fights on the Python reference and the Rust kernel, turn by turn on the same
dice tape. With `NPE_CODEX_EXPORT` pointing at the export, a row whose text
changed since translation stops converting and the receipt test fails.

Rows that D35E or PRC8 already execute (the SRD and ELH save feats, Power
Attack, Combat Expertise, Epic Prowess) stay theirs.

## Counts (export of 2026-12-05, 18,352 rows)

| family | rows | converted before | converted after |
|---|---:|---:|---:|
| feat | 1,244 | 4 (PRC8) | 39 (+35 here) |
| epic_feat | 154 | 5 (D35E) | 10 (+5 here) |

Converted here: Weapon Focus, Greater Weapon Focus, Weapon Specialization,
Greater Weapon Specialization, Epic Weapon Focus (2 books), Epic Weapon
Specialization, Power Critical, Dodge, Epic Dodge (2 books), Two-Weapon
Defense, Greater Two-Weapon Defense, Armor Skin (Complete Warrior), Draconic
Skin (2 books), Thri-Kreen Carapace, Illithid Skin, Phalanx Fighting, Shield
Specialization, Mage Slayer, Cerulean Fortitude/Reflexes/Will, Midnight
Augmentation, Word Given Form, Unbelievable Luck, Survivor's Luck, Reckless
Offense, Divine Might, Armor of God, Air/Law/Protection Devotion, Ascetic Mage,
True Believer, Divine Fortune, Enhanced Elan Resistance, Dexterous Fortitude,
Dexterous Will.

### Corpus-translator pass, batch 1 (export of 2026-12-08)

The table now holds 1,386 rows (feat 1,232, epic_feat 154); this converter
runs 112 of them (feat 104, epic_feat 8). Batch 1 read 120 queued rows:

* converted (5): Favored in Guild (+2 competence on the guild skill),
  Precocious Apprentice (+2 Spellcraft), Grenadier (+1 attack and damage with
  a splash weapon), PHB2 Melee Weapon Mastery (row title is OCR damage: "Focus
  with selected weapon, Weapon Special"; +2 attack and damage), ELH Epic Spell
  Focus (+6 to the school's save DCs, overlapping Spell Focus and Greater
  Spell Focus: opt in this one alone);
* no combat effect (37): item creation feats, languages, utility spell-likes,
  truename research and similar, with gap `source: no combat effect (...)`,
  the verdict scripts/importers/noncombat.py records;
* needs an engine piece (78): each with a specific `needs primitive: ...`
  gap, or a source verdict for duplicate section-header titles and rows that
  are alternative class features rather than feats.

### Corpus-translator pass, batch 2

Batch 2 read the next 120 queued rows (mostly Epic Level Handbook rows with
badly damaged OCR). 127 of the 1,386 rows now have a translation.

* converted (4): Tome of Magic Supernatural Crusader (+1 insight on attack
  and weapon damage against a foe with a supernatural ability, scope
  condition), Complete Champion Battle Blessing (quicken at no slot cost on
  paladin spells; the full-round-to-standard case is listed in omits), ELH Epic
  Reputation (+4 Bluff, Diplomacy, Gather Information, Intimidate, Perform)
  and ELH Epic Spell Penetration (+6 spell penetration, overlapping Spell
  Penetration and Greater Spell Penetration: opt in this one alone);
* no combat effect (9): Bonus Domain (both books), Augmented Alchemy, Epic
  Endurance, Epic Leadership, Legendary Climber, Commander, Leaper and
  Tracker;
* needs an engine piece (107): bardic music, wild shape, combat focus,
  natural weapon grants, energy resistance, Deflect Arrows, critical riders,
  automatic metamagic and others, each with a specific gap. Rows that add an
  alignment or enhancement damage rider or bypass DR stay blocked until the
  owner rules on DR bypass.

### Corpus-translator pass, batch 3

Batch 3 read the next 120 queued rows (the last ELH epic feats, then feats
A to C).

* converted (5): ELH Self-Concealment (10% miss chance per time taken, 50%
  at most; lost while denied Dexterity to AC is listed in omits), Races of
  the Wild Aerial Reflexes (Reflex bonus by flight maneuverability, scope
  condition: flying), PHB2 Armor Specialization (DR 2/- in the chosen
  masterwork armor), Complete Arcane Automatic Silent Spell (silent at no
  slot cost on 0- to 3rd-level spells) and Unearthed Arcana Aggressive (+2
  initiative, -1 AC; read from the UA scan repair);
* no combat effect (13): breaking objects, spells known, traps, climbing and
  jumping (two books), identifying items (two rows), domain spell list
  access, Perform, disguise, alchemical item creation, moving through trees,
  and Armor Proficiency (Light) as a sheet total. Where another converter's
  gap (prc8_feats) or the text screen still holds a row, noncombat.py leaves
  it gapped;
* needs an engine piece (102): reserve feats, essentia, sneak-attack trades,
  spell-slot conversions, tactical feats, metamagic and metapsionic riders,
  favored enemy, wild shape, bardic music and others, each with a specific
  gap. Alignment-DR rows stay blocked until the owner's DR-bypass ruling.

### Corpus-translator pass, batch 4

Batch 4 read the next 120 queued rows (feats C to D).

* converted (4 table rules): PHB2 Crossbow Sniper (damage bonus of half the
  Dexterity bonus with the chosen crossbow), Complete Arcane Collegiate
  Wizard (+2 Knowledge (arcana); extra spells known in omits), Dragon Magic
  Draconic Senses (Listen, Search and Spot bonus equal to the draconic feats
  held; senses in omits) and Races of the Dragon Draconic Arcane Grace (an
  arcane slot given up before a save for a bonus equal to its level);
* engine built-in (2): SRD Cleave (roster cleave) and Combat Reflexes (extra
  attacks of opportunity) run from the qualified feat;
* no combat effect (6): Disable Device and Open Lock, identifying creatures,
  breaking objects in a rage, bonus feat selection, disguising spellcasting
  and spells known. Where the noncombat text screen still holds a row,
  noncombat.py leaves it gapped;
* needs an engine piece (108): reserve feats, essentia, wild shape, turn
  undead uses, tactical feats, teamwork, combat focus, descriptor saves,
  attacks of opportunity, spell-triggered effects and others, each with a
  specific gap.

### Corpus-translator pass, batch 5

Batch 5 read the next 120 queued rows (feats D to F). None states a fight
effect the engine's primitives express whole, so none converts.

* no combat effect (11): Unearthed Arcana Distinctive (Reputation and
  Disguise; the export row is empty and was read from the UA scan), damage
  to objects (Eagle Claw Attack, Epic Sunder), powers and invocations known
  (Expanded Knowledge, Epic Expanded Knowledge, Extra Invocation), Endurance,
  Eschew Materials, Faster Healing, Expert Mountaineers and Expel Vestige;
* needs an engine piece (108): sneak-attack trades, extra daily uses of
  racial psi-like abilities, breath weapon, wild shape, turning, rage, ki
  and Stunning Fist uses, astral construct forms, truenamer, binder and
  shadowcaster magic, supernatural-ability alteration, descriptor saves,
  hit points, tactical feats and others, each with a specific gap. Evil
  Devotion stays blocked on the DR-bypass ruling;
* source (1): the Complete Arcane "EPIC FEATS" row is a chapter header
  bundling several feats, not one feat.

### Corpus-translator pass, batch 6

Batch 6 read the next 120 queued rows (feats F to I).

* translated (3): Guardian Spirit (a save reroll once a day; the two
  initiative rerolls are omitted), Infernal Sorcerer Howl (a spell slot
  spent on a 30-foot sonic cone, 1d6 per slot level, Fortitude half at
  DC 10 + slot level + Cha modifier; the sheet names the slot level) and
  Fortify Spell (metamagic: +2 spell penetration for one slot level higher).
  A table entry may now carry `dice`: `{name: [count formula, sides]}` binds
  `"<count>d<sides>"`, for damage whose dice scale with a parameter. `opt_in` puts a
  standard-action feat first in the sheet's order, so the fight uses it while
  its pool lasts and then the attacks;
* no combat effect (8): Focused Mind, Freerunner, Group Trance, Ignore
  Special Requirements, Improved Binding, Illithid Legacy, the Holy Warrior
  paladin variant and Improved Swimming;
* needs an engine piece (108): feat-granted spell-like abilities, racial
  psi-like trades, Stunning Fist uses, reserve feats, psionic focus state,
  descriptor saves, tactical feats, essentia, wild shape, bardic music,
  two-weapon riders, flight maneuverability and others, each with a
  specific gap. Fey Skin, Greater Resiliency, Glorious Weapons, Good
  Devotion and Holy Strike stay blocked on the DR-bypass ruling;
* source (1): the Complete Psionic "House Celare have the Wild Talent" row is
  a fragment of a sidebar, not a whole feat.

### Corpus-translator pass, batch 7

Batch 7 read the next 120 queued rows (feats I to M).

* translated (6): Insightful Reflexes (Intelligence for Dexterity on Reflex:
  the sheet gives both modifiers), Kobold Endurance (+4 Strength and
  Constitution checks; the environment, suffocation and grapple-escape bonuses
  are omitted), Initiate of Aasterinian (+2 competence Bluff, Disguise and
  Sleight of Hand, for a spellscale), Initiate of Garyx (Empower on a fire
  spell once a day with no slot increase), Maximize Spell-Like Ability
  (metamagic, three times a day, no slot increase) and Magic Devotion (once a
  day, a ranged touch bolt of 1d6 per two character levels at 30 feet + 5 per
  two levels; the energy type is not stated, so the damage is untyped);
* no combat effect (17): Initiate of Astilabor, Improved Familiar (two
  books), Jack of All Trades, Killoren Ancient, Leap of the Heavens,
  Lightfeet, Leadership, Leaping Climber, Legendary Climber, Legendary
  Tracker, Lucky Break, Lucky Catch, Lucky Fingers, Master Manipulator,
  Master of Undeath and Mind Over Body;
* needs an engine piece (93): combat maneuver modifiers, threat range,
  shaken and other conditions, rage state, psionic focus spent on single
  checks, reserve feats, bardic music, legacy items, soulknife strikes,
  metamagic cost reduction, energy resistance and others, each named;
* source (4): the Incendar wild talent row and two Complete Mage
  alternative-class-feature rows are fragments, not feats; Ironskin Chant's
  DR value is OCR-damaged (it also needs bardic music uses).

### Corpus-translator pass, batch 8

Batch 8 read the next 120 queued rows (feats M to R).

* translated (3): Menacing Demeanor (+4 Intimidate), Plant Devotion (once a
  day, +2 natural armor for 1 minute; the immediate action is taken as a
  swift one, and the fortification is omitted) and Ranged Weapon Mastery
  (+2 attack and damage with the chosen weapon; the other weapons of its
  damage type and the range increment are omitted);
* no combat effect (9): Night Haunt, Obscure Lore, Open Minded (two books),
  Opening Tap, Point It Out, Power Knowledge, Quick Swimmer and Rapid
  Metabolism (Night Haunt, Obscure Lore and Rapid Metabolism stay gaps in the
  coverage report: the non-combat screen or another converter still flags
  them);
* needs an engine piece (100): luck rerolls on skills and damage, faith
  points, chakra binding, psionic focus states and spends, caster and
  manifester level modifiers, mounted combat, monk stunning attacks, binder
  and truenamer magic, combat maneuvers at range and others, each named. The
  untyped extra damage dice of Psionic Weapon, Psionic Fist, Psionic Shot,
  Plunging Shot (two books), Powerful Charge and Rapid Assault wait on the DR
  ruling;
* source (8): two Talaire wild-talent sidebars, two alternative class
  features, a Complete Warrior column-interleaved fragment and a Races of the
  Dragon summary-table fragment are not feats; Nightsighted and Quick have no
  text in the export.

Damaged-row repairs: `translations.REPAIR` names, for a row whose own text is
OCR damage, the same feat in a second scan (file, heading line, line count).
`build --repair` stores that section in the private repair store
(`private/source-repairs/codex_dnd35_feat.json`); the table keeps only the
section's sha256 and place as the row's `repair` receipt, and the build stops
if a REPAIR row has no stored repair for its current text.

Run `python scripts/importers/codex_dnd35_feat.py gaps` for every gap reason
with its count. The largest: spellcasting or manifesting modifiers (144),
rows with no recognised combat mechanic (123), metamagic (87), no full text
in the export (63), movement (61), item creation (61), skill modifiers (51).
The engine primitives that would unlock the most combat feats: a modifier
that applies only to ranged attacks, one that applies only against a
designated foe or condition (flanking, charging, favored enemy), hit point and
initiative modifiers, damage reduction, and a psionic focus state.

## Using a feat

Feats are never bound automatically. A sheet opts in:

    python scripts/importers/codex_dnd35_feat.py fight hobgoblin \
        "Weapon Focus:weapon=Longsword" "Dodge" vs owlbear --count 20
    python scripts/importers/codex_dnd35_feat.py opt-in my.json \
        "Air Devotion:character_level=8" --out my-feats.json
    python scripts/importers/codex_dnd35_feat.py list

`Name@Book` picks a book where two books' translations differ. Weapon feats
refuse a sheet that also attacks with another weapon. Feats spending a class
resource (turn undead, spell slots, power points) need that pool on the sheet;
pools a feat grants itself (luck rerolls, once per day uses) are added.

Prerequisites: `codex_dnd35_feat.check_prerequisites(name, card, feats)`
returns pass/fail/review rows in the `prc8_feats` format; prerequisite items
the parser could not read are listed as one review row.

## Sheet key (pending #225)

When `SHEET_KEYS` from PR #225 is on main, add one entry to
`scripts/importers/__init__.py`:

    def _codex_feat(name, params, raw):
        from . import codex_dnd35_feat
        return codex_dnd35_feat.sheet_entry(name, params, raw)

    "codex_feat": (_codex_feat, {"book", "family"}, True),

after which a sheet can list `{"codex_feat": "Weapon Focus", "params":
{"weapon": "Longsword"}}` under `abilities`.

## Known limits

* "Designate an opponent" feats (Dodge, Epic Dodge, Midnight Augmentation,
  Word Given Form) are exact one on one; in a group fight they apply against
  every foe.
* Conditional feats (two weapons, heavy shield and light weapon, the chosen
  shield) are the sheet author's assertion that the condition holds.
* Reckless Offense is taken every turn while opted in.
* combat_log.line raises on a hit that deals no damage without a parry (an
  Epic Dodge cancellation or a concealment miss); the fight command prints
  those as "negated". The shared printer is not changed here.
