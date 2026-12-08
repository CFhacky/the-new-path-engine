# Recovered-text 40K Roleplay and WFRP rows

`scripts/importers/codex_recovered_warhammer.py` is a plug-in converter (see `scripts/importers/__init__.py`) for the rows of six Codex families whose text was missing from the Codex export and was later recovered from the owner's books into the private export (`"text_source": "recovered"`): wh40krp_weapon, wh40krp_armour, wh40krp_forcefield, wh40krp_gear, wfrp_gear and wfrp_mutation. Rows that already had text are left to the family converters; this module never claims them.

The recovered text is private. The converter reads the export at runtime (`$NEW_PATH_CODEX_EXPORT`, else `../private/codex-build/engine_data.json` beside the checkout) and commits nothing from it: a receipt carries the SHA-256 of a row's text, and the tests check that no run of recovered text is in the committed files. Without the export the converter claims nothing and its tests skip, saying why.

## What converts

No d100-to-d20 exchange rate is applied, because none is ratified. A row converts only where the source's own numbers fit an engine shape as they stand.

- **Weapons** become `profile` attacks for a wielder whose attack total and Strength Bonus the sheet supplies (the same contract as the D35E and 5e weapon converters). Damage is the source roll: the 40K dice and bonus, or WFRP 2e's 1d10 plus the Damage rating; melee adds the Strength Bonus and ranged does not, per both core rules. Maximum range is four times the listed Range in 40K Roleplay (all five core rulebooks) and the long range in WFRP 2e, in feet. Neither system multiplies damage on a critical, so the multiplier is 1. A 40K quality shown in the recovered table row or "Class:" line but missing from the row's special cell (an OCR split, for example Blast on a frag grenade) is applied.
- **Armour** that covers every hit location with one Armour Points value becomes the card's `dr`, which is what Armour Points do in both systems. Partial coverage, Primitive armour and armour whose text adds a rule do not convert.
- **Mutations** convert when every sentence of the effect is a melee natural attack with a stated damage (SB plus or minus N, or a Damage N hit: 1d10+N), Armour Points on all locations, a repeat-gain rule that raises that damage, or plain description, and the mutation carries no Fear points. The attack is a `profile` like a weapon's (the bearer's attack total and Strength Bonus come from the sheet, `gains` scales a stated repeat-gain increase), and the Armour Points add to the bearer's `dr` (natural Armour Points stack with worn armour). `apply_fragment` puts the result on a sheet. A Gift that grants a named mutation takes that mutation's result. Any other sentence names the row's gap; a mutation that would convert but for its Fear points is listed under that gap, since the engine has no Fear or Terror.
- **Force fields and gear** do not convert. Each gets the first rule the engine cannot express, found in its fields or text. Gear with no combat rule at all is described by `inert_item` (name, weight, cost, availability) but stays a gap, as `codex_dnd35_items` leaves mundane rows: no item registry accepts inert items, and a sheet's `inventory` takes only records sourced to a public URL.
- A 40K special cell that OCR ran into the weight column and the next table rows ends at the first piece with a digit; the entry's own table row is still checked for qualities.

The receipts list what a converted profile leaves to the engine: the d100 test and hit location, Righteous Fury (the engine's Fury applies), range-band modifiers, and 40K auto-fire modes, clip and reload.

## Counts and gaps

<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->
| Family | Recovered rows | Converted | Gap |
|---|---:|---:|---:|
| wfrp_gear | 104 | 17 | 87 |
| wfrp_mutation | 505 | 3 | 502 |
| wh40krp_armour | 140 | 29 | 111 |
| wh40krp_forcefield | 13 | 0 | 13 |
| wh40krp_gear | 587 | 0 | 587 |
| wh40krp_weapon | 585 | 59 | 526 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | needs primitive: armour penetration (Pen) | 298 | Long Las; Hand Cannon; Bolt Pistol |
| 2 | no combat rule: inert item (name, weight, cost, availability); no item registry accepts inert items | 264 | Backpack; Charm; Chrono |
| 3 | needs primitive: d100 test modifier | 205 | Additional Eye; Additional Eye; Chaos Were |
| 4 | needs primitive: d100 characteristic modifier (percent) | 160 | Addiction; Addiction; Agile |
| 5 | needs primitive: per-location armour points (partial coverage) | 125 | Hide Armour; Leather Skullcap; Leather Jerkin |
| 6 | needs primitive: d100 item damage effect | 55 | Explosive collar; Sacred Machine Oil; Slaught |
| 7 | needs primitive: braced Heavy weapon | 54 | MP Lascannon; Heavy Stubber; Heavy Bolter |
| 8 | needs primitive: target armour doubled against Primitive weapons | 50 | Hand Bow; Flintlock Pistol; Musket |
| 9 | needs primitive: WFRP talent grant | 46 | Blood Lust; Blood Lust; Boneless |
| 10 | needs primitive: d100 ranged utility (range bands) | 41 | Clothing; Glow-globe/Lamp pack; Lascutter |
| 11 | needs converter: random roll table in the effect | 38 | Bizarre Coloration; Bizarre Coloration; Bizarre Coloration |
| 12 | needs primitive: d100 Parry test modifier | 30 | Shield; Sword; Staff |
| 13 | needs primitive: per-location armour points | 24 | Elastic Limbs; Elastic Limbs; Hunchback |
| 14 | needs primitive: Fear or Terror | 23 | Fear of Blood; Fear of Blood; Fits |
| 15 | needs primitive: d100 characteristic modifier | 23 | Spook; Screamers; Cortex Implants |
| 16 | needs primitive: keep-highest damage dice (Impact) | 19 | Axe; Great Axe; Great Mace/Warhammer |
| 17 | no combat rule: descriptive or roleplaying effect | 18 | Cloven Hooves; Cloven Hooves; Feathered Hide |
| 18 | source: Natural Weapons talent rule not in the export (WFRP 2e core talents) | 18 | Bird’s Leg; Bird’s Leg; Centauroid |
| 19 | needs primitive: 40K Roleplay talent or trait grant | 17 | Ballistic Mechadendrite; Photo-visors/Photo-contacts; Augmented Senses |
| 20 | needs primitive: Fear points toward Fear and Terror (mutation) | 17 | Beak; Beak; Featureless Face |
| 21 | needs primitive: range-dependent damage (Scatter) | 17 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| 22 | needs primitive: percentile hit negation (Protection Rating) with overload roll | 13 | Astartes Combat Shield; Astartes Storm Shield; Iron Halo |
| 23 | needs primitive: critical value modifier (Precise) | 12 | Fangs; Fangs; Piercing Tongue |
| 24 | needs primitive: unparryable attack (Flexible) | 11 | Flail; Electro-Flail; Groxwhip |
| 25 | needs primitive: Insanity, Corruption or Fear | 10 | Amasec; De-Tox; Frenzon |
| 26 | needs primitive: area weapon (Blast) | 10 | Frag; Frag Grenade; Volonx Thunderclap |
| 27 | needs primitive: damage that ignores Armour Points | 10 | Acid Excretion; Acid Excretion; Brightly Patterned Skin |
| 28 | needs primitive: granted companion, steed, item or death effect | 10 | Chaos Spawn; Multiplication; Multiplication |
| 29 | needs primitive: hit locations | 10 | Enormous Head; Enormous Head; Limb Transference |
| 30 | needs primitive: stun on hit (Shocking) | 10 | Shock Maul; Officer s Cutlass; Shock Glove |
| 31 | needs primitive: toxin | 10 | Re-Breather; Rebreather; Shipboard Emergency Kit |
| 32 | needs primitive: toxin on hit (Toxic) | 10 | Needle Pistol; Needle Rifle; Virus |
| 33 | needs primitive: weapon jam | 10 | Bomb; Repeater Handgun; Repeater Pistol |
| 34 | source: rule given in another chapter or book | 10 | Chaos Spawn; Daemon Weapon; Daemonic Name |
| 35 | needs primitive: armour side rule in its text | 9 | Power Armour; Power Armour; Heavy Plate |
| 36 | needs primitive: Fatigue levels | 8 | Sacred Unguents; Slaught; Dilation Field |
| 37 | needs primitive: d100 Parry and Dodge modifier (Fast) | 8 | Wood Elf Hunting Spear; Tilean Pike; Demilance (Cavalry Spear) |
| 38 | needs converter: mutation rule sentence not read | 7 | Extra Fingers or Toes; Extra Fingers or Toes; Extra Fingers or Toes |
| 39 | needs primitive: Insanity Points or Corruption | 7 | Madness; Madness; Madness |
| 40 | needs primitive: WFRP skill grant | 7 | Extra Mouth; Extra Mouth; Extra Mouth |
| 41 | needs primitive: natural weapon with Strength Bonus damage | 7 | Prehensile Tail; Prehensile Tail; Prehensile Tail |
| 42 | needs primitive: Wounds healing on the d100 sheet | 6 | Autosanguine; Black Blood; Feral Healer’s Kit |
| 43 | needs primitive: ignore 1 Armour Point (Armour Piercing) | 6 | Elven Battle-Axe; Military Pick; Great Pick |
| 44 | needs primitive: reload taking a Full Action or more | 5 | Crossbow; Crossbow Pistol; Staff Sling |
| 45 | source: Pen cell not a number | 5 | Spectre; Eviscerator; Midnight |
| 46 | source: weapon rule given only in its text (Special) | 5 | Halberd; Repeater Crossbow; Duck-Foot |
| 47 | needs converter: natural ranged attack | 4 | Invisibility; Invisibility; Quadruped/Biped |
| 48 | needs converter: weapon with both melee and thrown profiles | 4 | Spear; Knife; Hesht |
| 49 | needs primitive: attack recharge after a random number of rounds | 4 | Breathe Fire; Breathe Fire; Spit Acid |
| 50 | needs primitive: crewed war machine | 4 | Bellybow; Bolt Thrower; Oxybeles |
| 51 | needs primitive: keep-highest damage dice (Tearing) | 4 | Vivisector; Twin Lasgun; Auto-Stubber |
| 52 | needs primitive: stun on hit (Pummelling) | 4 | Mace/Hammer; Gauntlet/Knuckle-duster; Spiked Tail |
| 53 | needs primitive: Primitive armour halved against non-Primitive weapons | 3 | Feudal Plate; Feudal World Plate; Feudal World Plate |
| 54 | needs primitive: d100 Parry test modifier (Defensive) | 3 | Sword; Quarterstaff; Shield |
| 55 | needs primitive: entangle on hit (Snare) | 3 | Bola; Lasso; Net |
| 56 | needs primitive: off-hand Parry (Balanced) | 3 | Buckler; Main Gauche; Sword-breaker |
| 57 | needs primitive: percentile hit negation (force field) | 3 | Sandbags; Immateria Ward; Crown of Prospero |
| 58 | needs primitive: vehicle-mounted weapon | 3 | Astartes Chainfist; Hellstrike Missiles; Hunter-Killer Missile |
| 59 | needs converter: damage depends on grip (one or two hands) | 2 | White Wolf Hammer; Orc Choppa |
| 60 | needs primitive: WFRP critical value modifier | 2 | Long Neck; Long Neck |
| 61 | needs primitive: WFRP initiative modifier | 2 | Eyestalks; Eyestalks |
| 62 | needs primitive: weapon cannot parry (Unwieldy) | 2 | Axe; Mancatcher |
| 63 | source: Armour Points 0 (utility item) | 2 | Great Wolf Pelt; Salamanders’ Mantle |
| 64 | source: no Armour Points value | 2 | Advanced Helmet Systems; Masking Screen |
| 65 | needs converter: qualities depend on grip (one or two hands) | 1 | Claymore |
| 66 | needs primitive: area weapon (Shrapnel) | 1 | Blunderbuss |
| 67 | needs primitive: area weapon and burning (Flame) | 1 | Tox Spray |
| 68 | needs primitive: automatic fire (degrees of success) | 1 | Knife |
| 69 | needs primitive: d100 Parry and Dodge modifier (Slow) | 1 | Khopesh |
| 70 | needs primitive: ignore Unnatural Toughness (Felling) | 1 | Soulfire Lance (Ranged) |
| 71 | needs primitive: living weapon (Living Weapon) | 1 | Snappa Gun |
| 72 | needs primitive: machine disruption field (Haywire) | 1 | Static Repeater |
| 73 | needs primitive: minimum damage die (Proven) | 1 | Cavalry Spear |
| 74 | needs primitive: post-hit wound damage (Crippling) | 1 | Needle of Desire |
| 75 | needs primitive: smoke cloud (Smoke) | 1 | Blind Grenade |
| 76 | needs primitive: stun on hit (Concussive) | 1 | Cruciform of the Crusade |
| 77 | source: armour carries a further rule in its notes | 1 | Mantle of Hate |
| 78 | source: granted mutation not in the export | 1 | Neiglish Rot |
<!-- end generated -->


The kernel parity tests (`tests/test_codex_recovered_warhammer.py`) fight each converted weapon (the control hobgoblin wields it at the fixture attack +5, Strength Bonus 3) and each converted armour (worn by the control evoker) for up to three rounds, and require identical turns on the Python reference and the Rust kernel.
