# Recovered-text 40K Roleplay and WFRP rows

`scripts/importers/codex_recovered_warhammer.py` is a plug-in converter (see `scripts/importers/__init__.py`) for the rows of six Codex families whose text was missing from the Codex export and was later recovered from the owner's books into the private export (`"text_source": "recovered"`): wh40krp_weapon, wh40krp_armour, wh40krp_forcefield, wh40krp_gear, wfrp_gear and wfrp_mutation. Rows that already had text are left to the family converters; this module never claims them.

The recovered text is private. The converter reads the export at runtime (`$NEW_PATH_CODEX_EXPORT`, else `../private/codex-build/engine_data.json` beside the checkout) and commits nothing from it: a receipt carries the SHA-256 of a row's text, and the tests check that no run of recovered text is in the committed files. Without the export the converter claims nothing and its tests skip, saying why.

## What converts

No d100-to-d20 exchange rate is applied, because none is ratified. A row converts only where the source's own numbers fit an engine shape as they stand.

- **Weapons** become `profile` attacks for a wielder whose attack total and Strength Bonus the sheet supplies (the same contract as the D35E and 5e weapon converters). Damage is the source roll: the 40K dice and bonus, or WFRP 2e's 1d10 plus the Damage rating; melee adds the Strength Bonus and ranged does not, per both core rules. Maximum range is four times the listed Range in 40K Roleplay (all five core rulebooks) and the long range in WFRP 2e, in feet. Neither system multiplies damage on a critical, so the multiplier is 1. A 40K quality shown in the recovered table row or "Class:" line but missing from the row's special cell (an OCR split, for example Blast on a frag grenade) is applied.
- **Weapon qualities the engine now carries**: Penetration (the Pen cell) becomes the profile's `pen`, which lowers the target's Armour Points (never below 0); the 40K Primitive quality becomes `primitive` (Armour Points doubled unless the armour is Primitive too); 40K Tearing and WFRP 2e Impact become `drop_lowest: 1` (one extra damage die, the lowest dropped: "roll two dice and choose the highest" for a one-die weapon; Dark Heresy's wording on a multi-die Tearing weapon stays a gap); WFRP 2e Armour Piercing is `pen: 1` ("ignore 1 Armour Point", Old World Armoury). A 40K Heavy weapon fires braced: the rule is `full_round` (bracing is a Half Action and "once braced the firer cannot move", Dark Heresy core); unbraced fire at -30 is not offered.
- **Armour** becomes the card's `armour` record and `dr`. One Armour Points value on every location is `{"points": AP}`; partial coverage is a location map `{"points": {head, arms, body, legs}, "table": "40k" | "wfrp"}` with 0 on the locations the piece does not cover, and each hit rolls d100 on that system's hit location table (40K: Dark Heresy core Table 7-7; WFRP 2e: Old World Bestiary Table AP-1). The card's `dr` counts the body's points. 40K Primitive armour carries `"primitive": true` (half its points, rounded up, against non-Primitive weapons). Armour whose text adds another rule does not convert.
- **Mutations** convert when every sentence of the effect is a melee natural attack with a stated damage (SB plus or minus N, or a Damage N hit: 1d10+N), Armour Points on all locations, a repeat-gain rule that raises that damage, or plain description, and the mutation carries no Fear points. The attack is a `profile` like a weapon's (the bearer's attack total and Strength Bonus come from the sheet, `gains` scales a stated repeat-gain increase), and the Armour Points add to the bearer's `dr` (natural Armour Points stack with worn armour). `apply_fragment` puts the result on a sheet. A Gift that grants a named mutation takes that mutation's result. Any other sentence names the row's gap; a mutation that would convert but for its Fear points is listed under that gap, since the engine has no Fear or Terror.
- **Force fields and gear** do not convert. Each gets the first rule the engine cannot express, found in its fields or text. Gear with no combat rule at all is described by `inert_item` (name, weight, cost, availability) but stays a gap, as `codex_dnd35_items` leaves mundane rows: no item registry accepts inert items, and a sheet's `inventory` takes only records sourced to a public URL.
- A 40K special cell that OCR ran into the weight column and the next table rows ends at the first piece with a digit; the entry's own table row is still checked for qualities.

The receipts list what a converted profile leaves to the engine: the d100 test, Righteous Fury (the engine's Fury applies), range-band modifiers, and 40K auto-fire modes, clip and reload.

## Counts and gaps

<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->
| Family | Recovered rows | Converted | Gap |
|---|---:|---:|---:|
| wfrp_gear | 104 | 54 | 50 |
| wfrp_mutation | 505 | 3 | 502 |
| wh40krp_armour | 140 | 113 | 27 |
| wh40krp_forcefield | 13 | 0 | 13 |
| wh40krp_gear | 587 | 0 | 587 |
| wh40krp_weapon | 585 | 176 | 409 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | no combat rule: inert item (name, weight, cost, availability); no item registry accepts inert items | 264 | Backpack; Charm; Chrono |
| 2 | needs primitive: d100 test modifier | 205 | Additional Eye; Additional Eye; Chaos Were |
| 3 | needs primitive: d100 characteristic modifier (percent) | 162 | Addiction; Addiction; Agile |
| 4 | needs primitive: d100 Parry test modifier | 96 | Axe; Hammer; Improvised |
| 5 | needs primitive: d100 item damage effect | 55 | Explosive collar; Sacred Machine Oil; Slaught |
| 6 | needs primitive: WFRP talent grant | 46 | Blood Lust; Blood Lust; Boneless |
| 7 | needs primitive: d100 ranged utility (range bands) | 41 | Clothing; Glow-globe/Lamp pack; Lascutter |
| 8 | needs converter: random roll table in the effect | 38 | Bizarre Coloration; Bizarre Coloration; Bizarre Coloration |
| 9 | needs primitive: weapon jam | 37 | Bomb; Firearm; Hochland Long Rifle |
| 10 | needs primitive: weapon destruction on parry (Power Field) | 34 | Power Blade; Omnissian Axe (Sollex); Power Fist (Mezoa) |
| 11 | needs primitive: area weapon (Blast) | 31 | Frag; Fire Bomb; Belasco Dueling Pistol |
| 12 | needs primitive: Fear or Terror | 23 | Fear of Blood; Fear of Blood; Fits |
| 13 | needs primitive: d100 characteristic modifier | 23 | Spook; Screamers; Cortex Implants |
| 14 | needs primitive: range-dependent damage (Scatter) | 23 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| 15 | needs primitive: area weapon and burning (Flame) | 22 | Hand Flamer; Flamer; Hand Flamer (Mezoa) |
| 16 | needs primitive: per-location armour points | 20 | Elastic Limbs; Elastic Limbs; Hunchback |
| 17 | needs primitive: armour side rule in its text | 19 | Hide Armour; Power Armour; Power Armour |
| 18 | needs primitive: reload taking a Full Action or more | 18 | Crossbow; Crossbow Pistol; Staff Sling |
| 19 | no combat rule: descriptive or roleplaying effect | 18 | Cloven Hooves; Cloven Hooves; Feathered Hide |
| 20 | source: Natural Weapons talent rule not in the export (WFRP 2e core talents) | 18 | Bird’s Leg; Bird’s Leg; Centauroid |
| 21 | needs primitive: 40K Roleplay talent or trait grant | 17 | Ballistic Mechadendrite; Photo-visors/Photo-contacts; Augmented Senses |
| 22 | needs primitive: Fear points toward Fear and Terror (mutation) | 17 | Beak; Beak; Featureless Face |
| 23 | needs primitive: automatic fire (degrees of success) | 15 | Heavy Stubber; Heavy Bolter; Krak |
| 24 | needs primitive: toxin on hit (Toxic) | 15 | Needle Pistol; Needle Rifle; Virus |
| 25 | needs primitive: unparryable attack (Flexible) | 14 | Flail; Electro-Flail; Groxwhip |
| 26 | source: weapon quality cell not a known quality | 14 | Legion Plasma Gun; Legion Plasma Pistol; Plasma Cannon |
| 27 | needs primitive: percentile hit negation (Protection Rating) with overload roll | 13 | Astartes Combat Shield; Astartes Storm Shield; Iron Halo |
| 28 | needs primitive: stun on hit (Shocking) | 13 | Shock Maul; Officer s Cutlass; Shock Glove |
| 29 | needs primitive: critical value modifier (Precise) | 12 | Fangs; Fangs; Piercing Tongue |
| 30 | needs primitive: stun on hit (Concussive) | 11 | Krak Grenade; Hunting Lance; Cruciform of the Crusade |
| 31 | needs converter: repeat-gain table for a natural attack | 10 | Horns; Horns; Horns |
| 32 | needs primitive: Insanity, Corruption or Fear | 10 | Amasec; De-Tox; Frenzon |
| 33 | needs primitive: damage that ignores Armour Points | 10 | Acid Excretion; Acid Excretion; Brightly Patterned Skin |
| 34 | needs primitive: granted companion, steed, item or death effect | 10 | Chaos Spawn; Multiplication; Multiplication |
| 35 | needs primitive: hit locations | 10 | Enormous Head; Enormous Head; Limb Transference |
| 36 | needs primitive: toxin | 10 | Re-Breather; Rebreather; Shipboard Emergency Kit |
| 37 | source: rule given in another chapter or book | 10 | Chaos Spawn; Daemon Weapon; Daemonic Name |
| 38 | needs primitive: Fatigue levels | 8 | Sacred Unguents; Slaught; Dilation Field |
| 39 | needs primitive: d100 Parry and Dodge modifier (Fast) | 8 | Wood Elf Hunting Spear; Tilean Pike; Demilance (Cavalry Spear) |
| 40 | source: weapon rule given only in its text (Special) | 8 | Halberd; Repeater Crossbow; Duck-Foot |
| 41 | needs converter: mutation rule sentence not read | 7 | Extra Fingers or Toes; Extra Fingers or Toes; Extra Fingers or Toes |
| 42 | needs primitive: Insanity Points or Corruption | 7 | Madness; Madness; Madness |
| 43 | needs primitive: WFRP skill grant | 7 | Extra Mouth; Extra Mouth; Extra Mouth |
| 44 | needs primitive: natural weapon with Strength Bonus damage | 7 | Prehensile Tail; Prehensile Tail; Prehensile Tail |
| 45 | needs primitive: weapon cannot parry (Unwieldy) | 7 | Great Weapon; Axe; Scythe |
| 46 | needs primitive: Penetration doubled at Short Range (Melta) | 6 | Digi-melta; Inferno Pistol; Legion Meltagun |
| 47 | needs primitive: Wounds healing on the d100 sheet | 6 | Autosanguine; Black Blood; Feral Healer’s Kit |
| 48 | needs primitive: d100 Parry and Dodge modifier (Slow) | 6 | Military Pick; Khopesh; Great Axe |
| 49 | needs primitive: post-hit wound damage (Crippling) | 6 | Harpoon Gun; Axon Razor; Thresher Support Gun |
| 50 | needs primitive: entangle on hit (Snare) | 5 | Bola; Lasso; Net |
| 51 | needs primitive: ignore Unnatural Toughness (Felling) | 5 | Long Las; Long-Las; Reaver Long Rifl e |
| 52 | needs primitive: stun on hit (Pummelling) | 5 | Mace/Hammer; Great Mace/Warhammer; Gauntlet/Knuckle-duster |
| 53 | needs primitive: two hits per success (Storm) | 5 | Storm Bolter (Mars); Astartes Storm Bolter; Ryza-pattern Storm Bolter |
| 54 | source: Pen cell not a number | 5 | Spectre; Eviscerator; Midnight |
| 55 | needs converter: natural ranged attack | 4 | Invisibility; Invisibility; Quadruped/Biped |
| 56 | needs converter: weapon with both melee and thrown profiles | 4 | Spear; Knife; Hesht |
| 57 | needs primitive: attack recharge after a random number of rounds | 4 | Breathe Fire; Breathe Fire; Spit Acid |
| 58 | needs primitive: crewed war machine | 4 | Bellybow; Bolt Thrower; Oxybeles |
| 59 | needs primitive: degrees-of-success riders (Razor Sharp doubles Pen) | 4 | Eviscerator; Flensing Blade; Chain Glaive |
| 60 | needs primitive: two hits per success (Twin-Linked) | 4 | Reaper Autocannon; Combi-Bolter; Legion Combi- bolter |
| 61 | needs converter: Armour Points cell not one number | 3 | Astartes Power Armour; Primitive Armour; Volcanis Shroud |
| 62 | needs primitive: d100 Parry test modifier (Defensive) | 3 | Sword; Quarterstaff; Shield |
| 63 | needs primitive: fire every other round (Recharge) | 3 | Plasma Pistol; Plasma Gun; Foul Sceptre |
| 64 | needs primitive: minimum damage die (Proven) | 3 | Astartes Infernus Pistol; Hell Hammer Lascannon; Cavalry Spear |
| 65 | needs primitive: off-hand Parry (Balanced) | 3 | Buckler; Main Gauche; Sword-breaker |
| 66 | needs primitive: percentile hit negation (force field) | 3 | Sandbags; Immateria Ward; Crown of Prospero |
| 67 | needs primitive: psychic channelling (Force) | 3 | Force Staff; Staff of Change; Force Dagger |
| 68 | needs primitive: vehicle-mounted weapon | 3 | Astartes Chainfist; Hellstrike Missiles; Hunter-Killer Missile |
| 69 | needs converter: damage depends on grip (one or two hands) | 2 | White Wolf Hammer; Orc Choppa |
| 70 | needs primitive: WFRP critical value modifier | 2 | Long Neck; Long Neck |
| 71 | needs primitive: WFRP initiative modifier | 2 | Eyestalks; Eyestalks |
| 72 | needs primitive: extra damage on Righteous Fury (Volatile) | 2 | Astartes Plasma Gun (Ragefire); Astartes Plasma Pistol |
| 73 | source: Armour Points 0 (utility item) | 2 | Great Wolf Pelt; Salamanders’ Mantle |
| 74 | source: armour carries a further rule in its notes | 2 | Obsidian Armour; Mantle of Hate |
| 75 | source: no Armour Points value | 2 | Advanced Helmet Systems; Masking Screen |
| 76 | source: quality cell holds other columns (OCR) | 2 | Shotcannon; Ryza-pattern Plasma Gun |
| 77 | needs converter: qualities depend on grip (one or two hands) | 1 | Claymore |
| 78 | needs primitive: Impact only in the first round (Tiring) | 1 | Morning Star |
| 79 | needs primitive: alternate fire mode (Maximal) | 1 | Plasma Pistol |
| 80 | needs primitive: area weapon (Shrapnel) | 1 | Blunderbuss |
| 81 | needs primitive: bonus damage against daemons (Holy) | 1 | Daemon Pike |
| 82 | needs primitive: ignore mundane armour (Warp Weapon) | 1 | Fang Dagger |
| 83 | needs primitive: living weapon (Living Weapon) | 1 | Snappa Gun |
| 84 | needs primitive: machine disruption field (Haywire) | 1 | Static Repeater |
| 85 | needs primitive: smoke cloud (Smoke) | 1 | Blind Grenade |
| 86 | needs primitive: variable damage multiplier (Unstable) | 1 | Morgauth Burn Caster |
| 87 | source: Tearing on a multi-die weapon (Dark Heresy wording) | 1 | Malleus Psycannon |
| 88 | source: granted mutation not in the export | 1 | Neiglish Rot |
<!-- end generated -->


The kernel parity tests (`tests/test_codex_recovered_warhammer.py`) fight each converted weapon (the control hobgoblin wields it at the fixture attack +5, Strength Bonus 3) and each converted armour (worn by the control evoker) for up to three rounds, and require identical turns on the Python reference and the Rust kernel.
