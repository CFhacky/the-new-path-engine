# Recovered-text 40K Roleplay and WFRP rows

`scripts/importers/codex_recovered_warhammer.py` is a plug-in converter (see `scripts/importers/__init__.py`) for the rows of six Codex families whose text was missing from the Codex export and was later recovered from the owner's books into the private export (`"text_source": "recovered"`): wh40krp_weapon, wh40krp_armour, wh40krp_forcefield, wh40krp_gear, wfrp_gear and wfrp_mutation. Rows that already had text are left to the family converters; this module never claims them.

The recovered text is private. The converter reads the export at runtime (`$NEW_PATH_CODEX_EXPORT`, else `../private/codex-build/engine_data.json` beside the checkout) and commits nothing from it: a receipt carries the SHA-256 of a row's text, and the tests check that no run of recovered text is in the committed files. Without the export the converter claims nothing and its tests skip, saying why.

## What converts

No d100-to-d20 exchange rate is applied, because none is ratified. A row converts only where the source's own numbers fit an engine shape as they stand.

- **Weapons** become `profile` attacks for a wielder whose attack total and Strength Bonus the sheet supplies (the same contract as the D35E and 5e weapon converters). Damage is the source roll: the 40K dice and bonus, or WFRP 2e's 1d10 plus the Damage rating; melee adds the Strength Bonus and ranged does not, per both core rules. Maximum range is four times the listed Range in 40K Roleplay (all five core rulebooks) and the long range in WFRP 2e, in feet. Neither system multiplies damage on a critical, so the multiplier is 1. A 40K quality shown in the recovered table row or "Class:" line but missing from the row's special cell (an OCR split, for example Blast on a frag grenade) is applied.
- **Armour** that covers every hit location with one Armour Points value becomes the card's `dr`, which is what Armour Points do in both systems. Partial coverage, Primitive armour and armour whose text adds a rule do not convert.
- **Force fields, gear and mutations** do not convert. Each gets the first rule the engine cannot express, found in its fields or text.

The receipts list what a converted profile leaves to the engine: the d100 test and hit location, Righteous Fury (the engine's Fury applies), range-band modifiers, and 40K auto-fire modes, clip and reload.

## Counts and gaps

<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->
| Family | Recovered rows | Converted | Gap |
|---|---:|---:|---:|
| wfrp_gear | 104 | 17 | 87 |
| wfrp_mutation | 505 | 0 | 505 |
| wh40krp_armour | 140 | 29 | 111 |
| wh40krp_forcefield | 13 | 0 | 13 |
| wh40krp_gear | 587 | 0 | 587 |
| wh40krp_weapon | 585 | 57 | 528 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | needs primitive: armour penetration (Pen) | 298 | Long Las; Hand Cannon; Bolt Pistol |
| 2 | no combat rule: utility or narrative item (possession only) | 264 | Backpack; Charm; Chrono |
| 3 | needs primitive: d100 test modifier | 217 | Additional Eye; Additional Eye; Blood Lust |
| 4 | needs primitive: d100 characteristic modifier (percent) | 186 | Acid Excretion; Acid Excretion; Addiction |
| 5 | no combat rule: descriptive or roleplaying effect | 138 | Bizarre Coloration; Bizarre Coloration; Bizarre Coloration |
| 6 | needs primitive: per-location armour points (partial coverage) | 125 | Hide Armour; Leather Skullcap; Leather Jerkin |
| 7 | needs primitive: d100 item damage effect | 55 | Explosive collar; Sacred Machine Oil; Slaught |
| 8 | needs primitive: braced Heavy weapon | 54 | MP Lascannon; Heavy Stubber; Heavy Bolter |
| 9 | needs primitive: target armour doubled against Primitive weapons | 50 | Hand Bow; Flintlock Pistol; Musket |
| 10 | needs primitive: d100 ranged utility (range bands) | 41 | Clothing; Glow-globe/Lamp pack; Lascutter |
| 11 | needs primitive: natural weapon with Strength Bonus damage | 39 | Bird’s Leg; Bird’s Leg; Claws |
| 12 | needs primitive: per-location armour points | 35 | Elastic Limbs; Elastic Limbs; Hunchback |
| 13 | needs primitive: d100 Parry test modifier | 30 | Shield; Sword; Staff |
| 14 | needs primitive: d100 characteristic modifier | 23 | Spook; Screamers; Cortex Implants |
| 15 | needs primitive: Fear or Terror | 22 | Fear of Blood; Fear of Blood; Fits |
| 16 | needs primitive: 40K Roleplay talent or trait grant | 17 | Ballistic Mechadendrite; Photo-visors/Photo-contacts; Augmented Senses |
| 17 | needs primitive: range-dependent damage (Scatter) | 17 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| 18 | needs primitive: percentile hit negation (Protection Rating) with overload roll | 13 | Astartes Combat Shield; Astartes Storm Shield; Iron Halo |
| 19 | needs primitive: Insanity Points or Corruption | 12 | Madness; Madness; Madness |
| 20 | needs primitive: unparryable attack (Flexible) | 11 | Flail; Electro-Flail; Groxwhip |
| 21 | needs primitive: Insanity, Corruption or Fear | 10 | Amasec; De-Tox; Frenzon |
| 22 | needs primitive: WFRP damage effect | 10 | Beak; Beak; Fangs |
| 23 | needs primitive: area weapon (Blast) | 10 | Frag; Frag Grenade; Volonx Thunderclap |
| 24 | needs primitive: stun on hit (Shocking) | 10 | Shock Maul; Officer s Cutlass; Shock Glove |
| 25 | needs primitive: toxin | 10 | Re-Breather; Rebreather; Shipboard Emergency Kit |
| 26 | needs primitive: toxin on hit (Toxic) | 10 | Needle Pistol; Needle Rifle; Virus |
| 27 | needs primitive: weapon jam | 10 | Bomb; Repeater Handgun; Repeater Pistol |
| 28 | needs primitive: armour side rule in its text | 9 | Power Armour; Power Armour; Heavy Plate |
| 29 | needs primitive: keep-highest damage dice (Impact) | 9 | Axe; Great Axe; Great Mace/Warhammer |
| 30 | needs primitive: Fatigue levels | 8 | Sacred Unguents; Slaught; Dilation Field |
| 31 | needs primitive: d100 Parry and Dodge modifier (Fast) | 8 | Wood Elf Hunting Spear; Tilean Pike; Demilance (Cavalry Spear) |
| 32 | needs primitive: Wounds healing on the d100 sheet | 6 | Autosanguine; Black Blood; Feral Healer’s Kit |
| 33 | needs primitive: reload taking a Full Action or more | 5 | Crossbow; Crossbow Pistol; Staff Sling |
| 34 | source: Pen cell not a number | 5 | Spectre; Eviscerator; Midnight |
| 35 | source: weapon rule given only in its text (Special) | 5 | Halberd; Repeater Crossbow; Duck-Foot |
| 36 | needs converter: weapon with both melee and thrown profiles | 4 | Spear; Knife; Hesht |
| 37 | needs primitive: crewed war machine | 4 | Bellybow; Bolt Thrower; Oxybeles |
| 38 | needs primitive: ignore 1 Armour Point (Armour Piercing) | 4 | Elven Battle-Axe; Military Pick; Great Pick |
| 39 | needs primitive: keep-highest damage dice (Tearing) | 4 | Vivisector; Twin Lasgun; Auto-Stubber |
| 40 | needs primitive: Primitive armour halved against non-Primitive weapons | 3 | Feudal Plate; Feudal World Plate; Feudal World Plate |
| 41 | needs primitive: d100 Parry test modifier (Defensive) | 3 | Sword; Quarterstaff; Shield |
| 42 | needs primitive: off-hand Parry (Balanced) | 3 | Buckler; Main Gauche; Sword-breaker |
| 43 | needs primitive: percentile hit negation (force field) | 3 | Sandbags; Immateria Ward; Crown of Prospero |
| 44 | needs primitive: vehicle-mounted weapon | 3 | Astartes Chainfist; Hellstrike Missiles; Hunter-Killer Missile |
| 45 | needs converter: damage depends on grip (one or two hands) | 2 | White Wolf Hammer; Orc Choppa |
| 46 | needs primitive: stun on hit (Pummelling) | 2 | Mace/Hammer; Gauntlet/Knuckle-duster |
| 47 | needs primitive: weapon cannot parry (Unwieldy) | 2 | Axe; Mancatcher |
| 48 | source: Armour Points 0 (utility item) | 2 | Great Wolf Pelt; Salamanders’ Mantle |
| 49 | source: damage cell not SB+N or N | 2 | Lasso; Net |
| 50 | source: no Armour Points value | 2 | Advanced Helmet Systems; Masking Screen |
| 51 | source: quality cell holds other columns (OCR) | 2 | Laspistol; Armageddon |
| 52 | needs converter: qualities depend on grip (one or two hands) | 1 | Claymore |
| 53 | needs primitive: area weapon (Shrapnel) | 1 | Blunderbuss |
| 54 | needs primitive: area weapon and burning (Flame) | 1 | Tox Spray |
| 55 | needs primitive: automatic fire (degrees of success) | 1 | Knife |
| 56 | needs primitive: d100 Parry and Dodge modifier (Slow) | 1 | Khopesh |
| 57 | needs primitive: entangle on hit (Snare) | 1 | Bola |
| 58 | needs primitive: ignore Unnatural Toughness (Felling) | 1 | Soulfire Lance (Ranged) |
| 59 | needs primitive: living weapon (Living Weapon) | 1 | Snappa Gun |
| 60 | needs primitive: machine disruption field (Haywire) | 1 | Static Repeater |
| 61 | needs primitive: minimum damage die (Proven) | 1 | Cavalry Spear |
| 62 | needs primitive: post-hit wound damage (Crippling) | 1 | Needle of Desire |
| 63 | needs primitive: smoke cloud (Smoke) | 1 | Blind Grenade |
| 64 | needs primitive: stun on hit (Concussive) | 1 | Cruciform of the Crusade |
| 65 | source: armour carries a further rule in its notes | 1 | Mantle of Hate |
<!-- end generated -->


The kernel parity tests (`tests/test_codex_recovered_warhammer.py`) fight each converted weapon (the control hobgoblin wields it at the fixture attack +5, Strength Bonus 3) and each converted armour (worn by the control evoker) for up to three rounds, and require identical turns on the Python reference and the Rust kernel.
