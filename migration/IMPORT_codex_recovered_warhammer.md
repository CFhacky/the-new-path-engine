# Recovered-text 40K Roleplay and WFRP rows

`scripts/importers/codex_recovered_warhammer.py` is a plug-in converter (see `scripts/importers/__init__.py`) for the rows of six Codex families whose text was missing from the Codex export and was later recovered from the owner's books into the private export (`"text_source": "recovered"`): wh40krp_weapon, wh40krp_armour, wh40krp_forcefield, wh40krp_gear, wfrp_gear and wfrp_mutation. Rows that already had text are left to the family converters; this module never claims them.

The recovered text is private. The converter reads the export at runtime (`$NEW_PATH_CODEX_EXPORT`, else `../private/codex-build/engine_data.json` beside the checkout) and commits nothing from it: a receipt carries the SHA-256 of a row's text, and the tests check that no run of recovered text is in the committed files. Without the export the converter claims nothing and its tests skip, saying why.

## What converts

No d100-to-d20 exchange rate is applied, because none is ratified. A row converts only where the source's own numbers fit an engine shape as they stand.

- **Weapons** become `profile` attacks for a wielder whose attack total and Strength Bonus the sheet supplies (the same contract as the D35E and 5e weapon converters). Damage is the source roll: the 40K dice and bonus, or WFRP 2e's 1d10 plus the Damage rating; melee adds the Strength Bonus and ranged does not, per both core rules. Maximum range is four times the listed Range in 40K Roleplay (all five core rulebooks) and the long range in WFRP 2e, in feet. Neither system multiplies damage on a critical, so the multiplier is 1. A 40K quality shown in the recovered table row or "Class:" line but missing from the row's special cell (an OCR split, for example Blast on a frag grenade) is applied.
- **Armour** that covers every hit location with one Armour Points value becomes the card's `dr`, which is what Armour Points do in both systems. Partial coverage, Primitive armour and armour whose text adds a rule do not convert.
- **Mutations** convert when every sentence of the effect is a melee natural attack with a stated damage (SB plus or minus N, or a Damage N hit: 1d10+N) or the Natural Weapons talent, Armour Points on all locations, a rolled or fixed change to a main-profile characteristic (WS, BS, S, T, Ag, Int, WP, Fel), a repeat-gain rule for these, or plain description, and the mutation carries no Fear points. The attack is a `profile` like a weapon's (the bearer's attack total and Strength Bonus come from the sheet, `gains` scales a stated repeat-gain increase). The Natural Weapons talent makes the bearer "count as being armed with a hand weapon" (`vendor/wfrp2e-foundry/packs/talents.db:108`), whose damage is SB with no qualities (`weapons.db:18`); its parry and disarm clauses are listed as omitted. The Armour Points add to the bearer's `dr` (natural Armour Points stack with worn armour). Each characteristic change is an initial `{op: "mod", stat: "char.<k>"}` modifier (`abilities.CHARACTERISTICS`, see `tests/test_wfrp_characteristics.py`): the source rolls it once when the mutation is gained, so the sheet supplies the result in `rolls` and the converter checks it lies within the stated dice (times `gains` for a change that repeats on each gain). The bearer's card must carry `characteristics`; a Strength change moves the Strength Bonus of every `sb_damage` profile, a Toughness change the Toughness Bonus held in `dr`, and the other six move only d100 tests, which the engine has none of (listed as omitted). `apply_fragment` puts the result on a sheet. A Gift that grants a named mutation takes that mutation's result. Any other sentence names the row's gap: the secondary profile (A, W, M, Mag), a characteristic halved, averaged or set to a value, and a rolled table stay gaps. A mutation that would convert but for its Fear points is listed under that gap: the engine has no Fear or Terror test, and the Tome of Corruption's rule for turning Fear points into Fear or Terror is not in the export.
- **Force fields and gear** do not convert. Each gets the first rule the engine cannot express, found in its fields or text. Gear with no combat rule at all keeps the tag `no combat rule: inert item` here; when the row also has a description and that description names no combat term, `scripts/importers/inert_items.py` converts it into an inert item record that a sheet's `inventory` carries (see [carried items](CARRIED_ITEMS.md#inert-items-from-the-codex)); `inert_item` returns that record.
- A 40K special cell that OCR ran into the weight column and the next table rows ends at the first piece with a digit; the entry's own table row is still checked for qualities.

The receipts list what a converted profile leaves to the engine: the d100 test and hit location, Righteous Fury (the engine's Fury applies), range-band modifiers, and 40K auto-fire modes, clip and reload.

## Counts and gaps

<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->
| Family | Recovered rows | Converted | Gap |
|---|---:|---:|---:|
| wfrp_gear | 104 | 17 | 87 |
| wfrp_mutation | 505 | 31 | 474 |
| wh40krp_armour | 140 | 29 | 111 |
| wh40krp_forcefield | 13 | 0 | 13 |
| wh40krp_gear | 587 | 0 | 587 |
| wh40krp_weapon | 585 | 59 | 526 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | needs primitive: armour penetration (Pen) | 298 | Long Las; Hand Cannon; Bolt Pistol |
| 2 | no combat rule: inert item (name, weight, cost, availability) | 264 | Backpack; Charm; Chrono |
| 3 | needs primitive: d100 test modifier | 229 | Addiction; Addiction; Additional Eye |
| 4 | needs primitive: per-location armour points (partial coverage) | 125 | Hide Armour; Leather Skullcap; Leather Jerkin |
| 5 | needs primitive: d100 item damage effect | 55 | Explosive collar; Sacred Machine Oil; Slaught |
| 6 | needs primitive: WFRP talent grant | 54 | Bird’s Leg; Bird’s Leg; Blood Lust |
| 7 | needs primitive: braced Heavy weapon | 54 | MP Lascannon; Heavy Stubber; Heavy Bolter |
| 8 | needs primitive: target armour doubled against Primitive weapons | 50 | Hand Bow; Flintlock Pistol; Musket |
| 9 | needs primitive: WFRP secondary characteristic (A, W, M, Mag) | 45 | Animalistic Legs; Animalistic Legs; Animalistic Legs |
| 10 | needs converter: random roll table in the effect | 44 | Bizarre Coloration; Bizarre Coloration; Bizarre Coloration |
| 11 | needs primitive: d100 ranged utility (range bands) | 41 | Clothing; Glow-globe/Lamp pack; Lascutter |
| 12 | needs primitive: Fear points toward Fear and Terror (mutation) | 39 | Beak; Beak; Beast with a Thousand… |
| 13 | needs primitive: per-location armour points | 31 | Elastic Limbs; Elastic Limbs; Hunchback |
| 14 | needs primitive: Fear or Terror | 30 | Cowardice; Cowardice; Detachable Limbs |
| 15 | needs primitive: d100 Parry test modifier | 30 | Shield; Sword; Staff |
| 16 | needs converter: gear characteristic or characteristic-test rule | 23 | Spook; Screamers; Cortex Implants |
| 17 | needs primitive: keep-highest damage dice (Impact) | 19 | Axe; Great Axe; Great Mace/Warhammer |
| 18 | no combat rule: descriptive or roleplaying effect | 18 | Cloven Hooves; Cloven Hooves; Feathered Hide |
| 19 | needs primitive: 40K Roleplay talent or trait grant | 17 | Ballistic Mechadendrite; Photo-visors/Photo-contacts; Augmented Senses |
| 20 | needs primitive: range-dependent damage (Scatter) | 17 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| 21 | needs converter: mutation rule sentence not read | 14 | Crystalline Body; Crystalline Body; Extra Fingers or Toes |
| 22 | needs primitive: percentile hit negation (Protection Rating) with overload roll | 13 | Astartes Combat Shield; Astartes Storm Shield; Iron Halo |
| 23 | needs primitive: critical value modifier (Precise) | 12 | Fangs; Fangs; Piercing Tongue |
| 24 | needs primitive: granted companion, steed, item or death effect | 12 | Chaos Spawn; Multiplication; Multiplication |
| 25 | needs primitive: unparryable attack (Flexible) | 11 | Flail; Electro-Flail; Groxwhip |
| 26 | needs converter: characteristic halved, averaged or set to a value | 10 | Cyclops; Cyclops; Puny |
| 27 | needs converter: natural weapon or limb rule beyond a plain attack | 10 | Burning Body; Burning Body; Prehensile Tail |
| 28 | needs primitive: Insanity, Corruption or Fear | 10 | Amasec; De-Tox; Frenzon |
| 29 | needs primitive: WFRP skill grant | 10 | Extra Mouth; Extra Mouth; Extra Mouth |
| 30 | needs primitive: area weapon (Blast) | 10 | Frag; Frag Grenade; Volonx Thunderclap |
| 31 | needs primitive: damage that ignores Armour Points | 10 | Acid Excretion; Acid Excretion; Brightly Patterned Skin |
| 32 | needs primitive: hit locations | 10 | Enormous Head; Enormous Head; Limb Transference |
| 33 | needs primitive: stun on hit (Shocking) | 10 | Shock Maul; Officer s Cutlass; Shock Glove |
| 34 | needs primitive: toxin | 10 | Re-Breather; Rebreather; Shipboard Emergency Kit |
| 35 | needs primitive: toxin on hit (Toxic) | 10 | Needle Pistol; Needle Rifle; Virus |
| 36 | needs primitive: weapon jam | 10 | Bomb; Repeater Handgun; Repeater Pistol |
| 37 | source: rule given in another chapter or book | 10 | Chaos Spawn; Daemon Weapon; Daemonic Name |
| 38 | needs primitive: armour side rule in its text | 9 | Power Armour; Power Armour; Heavy Plate |
| 39 | needs primitive: Fatigue levels | 8 | Sacred Unguents; Slaught; Dilation Field |
| 40 | needs primitive: d100 Parry and Dodge modifier (Fast) | 8 | Wood Elf Hunting Spear; Tilean Pike; Demilance (Cavalry Spear) |
| 41 | needs primitive: Insanity Points or Corruption | 7 | Madness; Madness; Madness |
| 42 | needs primitive: Wounds healing on the d100 sheet | 6 | Autosanguine; Black Blood; Feral Healer’s Kit |
| 43 | needs primitive: ignore 1 Armour Point (Armour Piercing) | 6 | Elven Battle-Axe; Military Pick; Great Pick |
| 44 | needs primitive: reload taking a Full Action or more | 5 | Crossbow; Crossbow Pistol; Staff Sling |
| 45 | source: Pen cell not a number | 5 | Spectre; Eviscerator; Midnight |
| 46 | source: weapon rule given only in its text (Special) | 5 | Halberd; Repeater Crossbow; Duck-Foot |
| 47 | needs converter: characteristic change not a stated amount | 4 | Growth; Growth; Growth |
| 48 | needs converter: natural ranged attack | 4 | Invisibility; Invisibility; Quadruped/Biped |
| 49 | needs converter: weapon with both melee and thrown profiles | 4 | Spear; Knife; Hesht |
| 50 | needs primitive: attack recharge after a random number of rounds | 4 | Breathe Fire; Breathe Fire; Spit Acid |
| 51 | needs primitive: crewed war machine | 4 | Bellybow; Bolt Thrower; Oxybeles |
| 52 | needs primitive: keep-highest damage dice (Tearing) | 4 | Vivisector; Twin Lasgun; Auto-Stubber |
| 53 | needs primitive: stun on hit (Pummelling) | 4 | Mace/Hammer; Gauntlet/Knuckle-duster; Spiked Tail |
| 54 | needs primitive: Primitive armour halved against non-Primitive weapons | 3 | Feudal Plate; Feudal World Plate; Feudal World Plate |
| 55 | needs primitive: d100 Parry test modifier (Defensive) | 3 | Sword; Quarterstaff; Shield |
| 56 | needs primitive: entangle on hit (Snare) | 3 | Bola; Lasso; Net |
| 57 | needs primitive: off-hand Parry (Balanced) | 3 | Buckler; Main Gauche; Sword-breaker |
| 58 | needs primitive: percentile hit negation (force field) | 3 | Sandbags; Immateria Ward; Crown of Prospero |
| 59 | needs primitive: vehicle-mounted weapon | 3 | Astartes Chainfist; Hellstrike Missiles; Hunter-Killer Missile |
| 60 | needs converter: damage depends on grip (one or two hands) | 2 | White Wolf Hammer; Orc Choppa |
| 61 | needs primitive: WFRP critical value modifier | 2 | Long Neck; Long Neck |
| 62 | needs primitive: WFRP damage effect | 2 | Blood Substitution; Blood Substitution |
| 63 | needs primitive: WFRP initiative modifier | 2 | Eyestalks; Eyestalks |
| 64 | needs primitive: weapon cannot parry (Unwieldy) | 2 | Axe; Mancatcher |
| 65 | source: Armour Points 0 (utility item) | 2 | Great Wolf Pelt; Salamanders’ Mantle |
| 66 | source: no Armour Points value | 2 | Advanced Helmet Systems; Masking Screen |
| 67 | needs converter: qualities depend on grip (one or two hands) | 1 | Claymore |
| 68 | needs primitive: area weapon (Shrapnel) | 1 | Blunderbuss |
| 69 | needs primitive: area weapon and burning (Flame) | 1 | Tox Spray |
| 70 | needs primitive: automatic fire (degrees of success) | 1 | Knife |
| 71 | needs primitive: d100 Parry and Dodge modifier (Slow) | 1 | Khopesh |
| 72 | needs primitive: ignore Unnatural Toughness (Felling) | 1 | Soulfire Lance (Ranged) |
| 73 | needs primitive: living weapon (Living Weapon) | 1 | Snappa Gun |
| 74 | needs primitive: machine disruption field (Haywire) | 1 | Static Repeater |
| 75 | needs primitive: minimum damage die (Proven) | 1 | Cavalry Spear |
| 76 | needs primitive: post-hit wound damage (Crippling) | 1 | Needle of Desire |
| 77 | needs primitive: smoke cloud (Smoke) | 1 | Blind Grenade |
| 78 | needs primitive: stun on hit (Concussive) | 1 | Cruciform of the Crusade |
| 79 | source: armour carries a further rule in its notes | 1 | Mantle of Hate |
| 80 | source: granted mutation not in the export | 1 | Neiglish Rot |
<!-- end generated -->


The kernel parity tests (`tests/test_codex_recovered_warhammer.py`) fight each converted weapon (the control hobgoblin wields it at the fixture attack +5, Strength Bonus 3) each converted armour (worn by the control evoker) and each converted mutation (borne by the control hobgoblin with the fixture characteristics, all 41, and the least legal roll of each change) for up to three rounds, and require identical turns on the Python reference and the Rust kernel.
