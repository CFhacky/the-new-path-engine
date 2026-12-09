# Recovered-text 40K Roleplay and WFRP rows

`scripts/importers/codex_recovered_warhammer.py` is a plug-in converter (see `scripts/importers/__init__.py`) for the rows of six Codex families whose text was missing from the Codex export and was later recovered from the owner's books into the private export (`"text_source": "recovered"`): wh40krp_weapon, wh40krp_armour, wh40krp_forcefield, wh40krp_gear, wfrp_gear and wfrp_mutation. Rows that already had text are left to the family converters; this module never claims them.

The recovered text is private. The converter reads the export at runtime (`$NEW_PATH_CODEX_EXPORT`, else `../private/codex-build/engine_data.json` beside the checkout) and commits nothing from it: a receipt carries the SHA-256 of a row's text, and the tests check that no run of recovered text is in the committed files. Without the export the converter claims nothing and its tests skip, saying why.

## What converts

No d100-to-d20 exchange rate is applied, because none is ratified. A row converts only where the source's own numbers fit an engine shape as they stand.

- **Weapons** become `profile` attacks for a wielder whose attack total and Strength Bonus the sheet supplies (the same contract as the D35E and 5e weapon converters). Damage is the source roll: the 40K dice and bonus, or WFRP 2e's 1d10 plus the Damage rating; melee adds the Strength Bonus and ranged does not, per both core rules. Maximum range is four times the listed Range in 40K Roleplay (all five core rulebooks) and the long range in WFRP 2e, in feet. Neither system multiplies damage on a critical, so the multiplier is 1. A 40K quality shown in the recovered table row or "Class:" line but missing from the row's special cell (an OCR split, for example Blast on a frag grenade) is applied.
- **Weapon qualities the engine now carries**: Penetration (the Pen cell) becomes the profile's `pen`, which lowers the target's Armour Points (never below 0); the 40K Primitive quality becomes `primitive` (Armour Points doubled unless the armour is Primitive too); 40K Tearing and WFRP 2e Impact become `drop_lowest: 1` (one extra damage die, the lowest dropped: "roll two dice and choose the highest" for a one-die weapon; Dark Heresy's wording on a multi-die Tearing weapon stays a gap); WFRP 2e Armour Piercing is `pen: 1` ("ignore 1 Armour Point", Old World Armoury). A 40K Heavy weapon fires braced: the rule is `full_round` (bracing is a Half Action and "once braced the firer cannot move", Dark Heresy core); unbraced fire at -30 is not offered.
- **Armour** becomes the card's `armour` record and `dr`. One Armour Points value on every location is `{"points": AP}`; partial coverage is a location map `{"points": {head, arms, body, legs}, "table": "40k" | "wfrp"}` with 0 on the locations the piece does not cover, and each hit rolls d100 on that system's hit location table (40K: Dark Heresy core Table 7-7; WFRP 2e: Old World Bestiary Table AP-1). The card's `dr` counts the body's points. 40K Primitive armour carries `"primitive": true` (half its points, rounded up, against non-Primitive weapons). Armour whose text adds another rule does not convert.
- **Mutations** convert when every sentence of the effect is a melee natural attack with a stated damage (SB plus or minus N, or a Damage N hit: 1d10+N) or the Natural Weapons talent, Armour Points on all locations, a rolled or fixed change to a main-profile characteristic (WS, BS, S, T, Ag, Int, WP, Fel), a repeat-gain rule for these, or plain description. The attack is a `profile` like a weapon's (the bearer's attack total and Strength Bonus come from the sheet, `gains` scales a stated repeat-gain increase). The Natural Weapons talent makes the bearer "count as being armed with a hand weapon" (`vendor/wfrp2e-foundry/packs/talents.db:108`), whose damage is SB with no qualities (`weapons.db:18`); its parry and disarm clauses are listed as omitted. The Armour Points add to the bearer's `dr` (natural Armour Points stack with worn armour). Each characteristic change is an initial `{op: "mod", stat: "char.<k>"}` modifier (`abilities.CHARACTERISTICS`, see `tests/test_wfrp_characteristics.py`): the source rolls it once when the mutation is gained, so the sheet supplies the result in `rolls` and the converter checks it lies within the stated dice (times `gains` for a change that repeats on each gain). The bearer's card must carry `characteristics`; a Strength change moves the Strength Bonus of every `sb_damage` profile, a Toughness change the Toughness Bonus held in `dr`, and the other six move only d100 tests, which the engine has none of (listed as omitted). `apply_fragment` puts the result on a sheet. A Gift that grants a named mutation takes that mutation's result. Any other sentence names the row's gap: the secondary profile (A, W, M, Mag), a characteristic halved, averaged or set to a value, and a rolled table stay gaps. Fear points (Tome of Corruption p.26, Mutations and Fear) are the fragment's `fear_points`: `apply_fragment` adds them to the bearer's total, and the total grants one talent in place of the one it held before (`fear_talent`): Menacing at 1 (+10 to Intimidate and Torture tests, `test.intimidate` and `test.torture`), Unsettling at 2 to 4 (on the bearer's first turn its opponent makes a Will Power test or takes -10 Weapon Skill and Ballistic Skill, also -2 attack and -1 Parry by the 40K idiom table's 10% steps; the opponent tests again at the start of each of its turns until it passes, `abilities` RETEST). Frightening (5 or more) and Terrifying (10 or more) cause Fear and Terror, whose test is in the WFRP 2e core rulebook, which is not in the export: such a mutation, or a total that reaches 5, keeps that gap. `python fight.py bandit-wfrp+mutation-metallic-skin bandit-wfrp` gives a fighter a converted mutation.
- **Force fields and gear** do not convert. Each gets the first rule the engine cannot express, found in its fields or text. Gear with no combat rule at all keeps the tag `no combat rule: inert item` here; when the row also has a description and that description names no combat term, `scripts/importers/inert_items.py` converts it into an inert item record that a sheet's `inventory` carries (see [carried items](CARRIED_ITEMS.md#inert-items-from-the-codex)); `inert_item` returns that record.
- **Hand translations.** Rows the patterns above do not read were translated by hand from each row's text, in rank order from the corpus-translator queue, and committed in `scripts/importers/data/codex_recovered_warhammer/rules.json` (rules, numbers and the SHA-256 of every export row of that name; no book text). An entry is a parsed mutation (a natural attack with its repeat-gain step, or rolled characteristic changes the sheet supplies), a parsed weapon (the Baleful Eye fires its named pistol's profile at a Range of 10 m; the Exsanguinator strikes as the Astartes combat knife it counts as; the Exitus Rifle fires its own table row, the export's next-section heading "Melta Weapons" having been read as a quality), unconditional d100 test modifiers (drugs whose side effect outlasts any fight; a medi-kit's Medicae bonus; an auspex's Awareness bonus), an armour record for armour whose prose states no fight rule beyond its table cells (the side-rule screen stops on words such as "only" or "bonus" in a description; the record is validated as the card's `armour`, and any non-fight rider, such as a Survival or Concealment bonus, is listed as omitted), or the row's verdict: the first missing primitive, a source fault, or a no-combat verdict that `scripts/importers/noncombat.py` reads. An entry applies only while every row's text still has a listed digest; otherwise the row reports `source: text changed since its hand translation`. A hand-read mutation takes its Fear points from the row's Fear cell, as for the patterns, and may list unconditional d100 test modifiers (`tests`).
- A 40K special cell that OCR ran into the weight column and the next table rows ends at the first piece with a digit; the entry's own table row is still checked for qualities.

The receipts list what a converted profile leaves to the engine: the d100 test, Righteous Fury (the engine's Fury applies), range-band modifiers, and 40K auto-fire modes, clip and reload.

## Counts and gaps

<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->
| Family | Recovered rows | Converted | Gap |
|---|---:|---:|---:|
| wfrp_gear | 104 | 55 | 49 |
| wfrp_mutation | 505 | 106 | 399 |
| wh40krp_armour | 140 | 119 | 21 |
| wh40krp_forcefield | 13 | 0 | 13 |
| wh40krp_gear | 587 | 32 | 555 |
| wh40krp_weapon | 585 | 207 | 378 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | no combat rule: inert item (name, weight, cost, availability) | 227 | Backpack; Charm; Chrono |
| 2 | needs primitive: weapon destruction on parry (Power Field) | 46 | Power Blade; Power Sword; Omnissian Axe (Sollex) |
| 3 | needs primitive: weapon jam | 38 | Bomb; Firearm; Hochland Long Rifle |
| 4 | needs primitive: area weapon (Blast) | 31 | Frag; Fire Bomb; Multi-Melta (Mars) |
| 5 | needs primitive: d100 ranged utility (range bands) | 31 | Clothing; Glow-globe/Lamp pack; Lascutter |
| 6 | no combat rule: descriptive or roleplaying effect | 31 | Bizarre Coloration; Bizarre Coloration; Bizarre Coloration |
| 7 | needs primitive: WFRP secondary characteristic (A, W, M, Mag) | 30 | Animalistic Legs; Animalistic Legs; Animalistic Legs |
| 8 | needs primitive: range-dependent damage (Scatter) | 23 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| 9 | needs primitive: area weapon and burning (Flame) | 22 | Hand Flamer; Flamer; Hand Flamer (Mezoa) |
| 10 | needs primitive: Fear or Terror | 20 | Detachable Limbs; Detachable Limbs; Fear of Blood |
| 11 | needs primitive: reload taking a Full Action or more | 18 | Crossbow; Crossbow Pistol; Staff Sling |
| 12 | needs converter: implant effect depends on Craftsmanship grade | 17 | Bionic Arm; Cortex Implants; Cybernetic Senses |
| 13 | needs primitive: automatic fire (degrees of success) | 17 | Heavy Stubber; Heavy Bolter; Krak |
| 14 | needs primitive: toxin on hit (Toxic) | 17 | Needle Pistol; Needle Rifle; Virus |
| 15 | needs primitive: unparryable attack (Flexible) | 16 | Flail; Electro-Flail; Groxwhip |
| 16 | needs primitive: stun on hit (Shocking) | 15 | Shock Maul; Officer s Cutlass; Shock Glove |
| 17 | needs primitive: damage die cap (Primitive X) | 14 | Hand Bow; Bow; Sling |
| 18 | needs primitive: defender's Parry and Dodge modifier against this weapon (Fast) | 13 | Wood Elf Hunting Spear; Tilean Pike; Demilance (Cavalry Spear) |
| 19 | needs primitive: percentile hit negation (Protection Rating) with overload roll | 13 | Astartes Combat Shield; Astartes Storm Shield; Iron Halo |
| 20 | needs primitive: stun on hit (Concussive) | 13 | Krak Grenade; Hunting Lance; Cruciform of the Crusade |
| 21 | needs primitive: Fear and Terror tests (Frightening and Terrifying; the WFRP 2e core rule is not in the export) | 11 | Inside Out; Inside Out; Pseudo-Daemonhood |
| 22 | needs primitive: weapon cannot parry (Unwieldy) | 11 | Great Weapon; Axe; Scythe |
| 23 | needs primitive: critical value modifier (Precise) | 10 | Fangs; Fangs; Piercing Tongue |
| 24 | needs primitive: damage that ignores Armour Points | 10 | Acid Excretion; Acid Excretion; Breathe Fire |
| 25 | needs primitive: WFRP talent grant | 8 | Bird’s Leg; Bird’s Leg; Blood Lust |
| 26 | needs primitive: hit locations | 8 | Enormous Head; Enormous Head; Limb Transference |
| 27 | needs primitive: ignore Unnatural Toughness (Felling) | 8 | Long Las; Long-Las; Reaver Long Rifl e |
| 28 | needs primitive: psychic channelling (Force) | 8 | Sacris Claymore; Force Sword; Force Staff |
| 29 | needs primitive: skill, utility or out-of-combat benefit (Acute Hearing Talent: hearing Perception Tests) | 7 | Extra Ear; Extra Ear; Extra Ear |
| 30 | source: Fear points cell not a single number | 7 | Extra Nose; Extra Nose; Extra Nose |
| 31 | source: weapon rule given only in its text (Special) | 7 | Halberd; Shield; Repeater Crossbow |
| 32 | needs primitive: defender's Parry and Dodge modifier against this weapon (Slow) | 6 | Military Pick; Khopesh; Great Axe |
| 33 | needs primitive: post-hit wound damage (Crippling) | 6 | Harpoon Gun; Axon Razor; Thresher Support Gun |
| 34 | needs primitive: random mutation table roll (grants another mutation) | 6 | Chaos Mutation; Chaos Mutation; Chaos Mutation |
| 35 | needs primitive: stun on hit (Pummelling) | 6 | Mace/Hammer; Great Mace/Warhammer; Gauntlet/Knuckle-duster |
| 36 | needs converter: random roll table in the effect (Beastman type) and race change | 5 | Turnskin; Turnskin; Turnskin |
| 37 | needs converter: random roll table in the effect (body part and extent) | 5 | Overgrown Body Part; Overgrown Body Part; Overgrown Body Part |
| 38 | needs primitive: Insanity Points or Corruption | 5 | Madness; Madness; Madness |
| 39 | needs primitive: WFRP secondary characteristic (Movement) in two of the three rolled forms | 5 | Extra Joints; Extra Joints; Extra Joints |
| 40 | needs primitive: WFRP skill grant (Ventriloquism) | 5 | Extra Mouth; Extra Mouth; Extra Mouth |
| 41 | needs primitive: alternate fire mode (Maximal) | 5 | Plasma Pistol; Legion Plasma Gun; Legion Plasma Pistol |
| 42 | needs primitive: area weapon (Spray) | 5 | Flamer; Hand Flamer; Heavy Flamer |
| 43 | needs primitive: character replaced by a new one (Starting Careers roll, new Skills and Talents, 2d10 x 100 XP) and 1d10/2 Insanity Points | 5 | Soul Destruction; Soul Destruction; Soul Destruction |
| 44 | needs primitive: d100 test modifier against one source (Toughness Tests against airborne toxins and gas weapons, +20) | 5 | Bionic Respiratory System; Bionic Respiratory System; Bionic Respiratory System |
| 45 | needs primitive: degrees-of-success riders (Razor Sharp doubles Pen) | 5 | Eviscerator; Flensing Blade; Chain Glaive |
| 46 | needs primitive: entangle on hit (Snare) | 5 | Bola; Lasso; Net |
| 47 | needs primitive: fire every other round (Recharge) | 5 | Plasma Pistol; Plasma Gun; Suppression Shield |
| 48 | needs primitive: two hits per success (Storm) | 5 | Storm Bolter (Mars); Astartes Storm Bolter; Ryza-pattern Storm Bolter |
| 49 | needs primitive: weapon side rule in its text | 5 | Shield; Hand Cannon; Neuro-Gauntlet |
| 50 | needs converter: one gear row with a d100 test modifier, a smoke censer and a weapon (+10 Tech-Use; -5 Weapon Skill Tests for living creatures within 2 m for a Round as a Half Action; knife with Defensive and Mono) | 4 | Utility Mechadendrite; Utility Mechadendrite; Utility Mechadendrite |
| 51 | needs converter: random roll table in the effect (body part and donor animal) | 4 | Zoological Mutation; Zoological Mutation; Zoological Mutation |
| 52 | needs primitive: Penetration doubled at Short Range (Melta) | 4 | Inferno Pistol; Legion Meltagun; Meltagun |
| 53 | needs primitive: WFRP Flier or Hoverer movement (rolled wing size) | 4 | Wings; Wings; Wings |
| 54 | needs primitive: crewed war machine | 4 | Bellybow; Bolt Thrower; Oxybeles |
| 55 | needs primitive: d100 test modifier against one source (Toughness Tests against gas, +20) | 4 | Filtration Plugs; Filtration Plugs; Filtration Plugs |
| 56 | needs primitive: darkness penalties ignored and +20 vision-based Perception at night, with +10 Perception-based Tests and a telescopic sight | 4 | Optical Mechadendrite; Optical Mechadendrite; Optical Mechadendrite |
| 57 | needs primitive: darkness penalties ignored, and a d100 test modifier at night (+20 vision-based Perception) | 4 | Infra-Red Goggles; Preysense Goggles; Preysense Goggles |
| 58 | needs primitive: immunity to gas effects (gas weapons and toxic atmospheres) | 4 | Re-Breather; Rebreather; Rebreather |
| 59 | needs primitive: profile averaged with a Fleshhound's (Chapter XVIII) and a granted Gift (Face of a Fleshhound) | 4 | Cross-Breed; Cross-breed; Cross-Breed |
| 60 | needs primitive: skill, utility or out-of-combat benefit (+30 Security Tests to open locks) | 4 | Multikey; Multikey; Multikey |
| 61 | needs primitive: two hits per success (Twin-Linked) | 4 | Reaper Autocannon; Combi-Bolter; Legion Combi- bolter |
| 62 | source: rule given in another chapter (Daemonic Names, Chapter XVIII p.239) | 4 | Daemonic Name; Daemonic Name; Daemonic Name |
| 63 | needs converter: demolition charge blast sized by the charge's weight (3d10 Explosive plus 2 per kg, 5 m radius per kg) | 3 | Demolition Charge; Demolition Charge; Demolition Charge |
| 64 | needs converter: one gear row with d100 test modifiers and an improvised weapon (+10 Medicae and Interrogation, chainscalpel 1d5 R) | 3 | Medicae Mechadendrite; Medicae Mechadendrite; Medicae Mechadendrite |
| 65 | needs converter: repeat-gain table for a natural attack | 3 | Horns; Horns; Horns |
| 66 | needs converter: weapon with both melee and thrown profiles | 3 | Spear; Knife; Spear of Countless Eyes |
| 67 | needs primitive: 40K Flyer (12) movement trait and jump movement (jump pack) | 3 | Jump Pack; Jump Pack; Seraphim Jump Pack |
| 68 | needs primitive: Frenzy talent and immunity to Fear for 1d10 minutes (drug) | 3 | Frenzon; Frenzon; Frenzon |
| 69 | needs primitive: WFRP talent grant (Frenzy) and hybrid-form profile changes while frenzied | 3 | Were; Were; Were |
| 70 | needs primitive: bonus damage against daemons (Sanctified) | 3 | Purgatus Crossbow; Hellax Infernus; Malleus Psycannon |
| 71 | needs primitive: characteristic Bonus increase (Agility and Perception Bonus +3 for 2d10 minutes), then a Toughness Test or -20 Agility and Perception Tests for 1d5 hours | 3 | Slaught; Slaught; Slaught |
| 72 | needs primitive: concealed mutations revealed on entering melee | 3 | Illusion of Normality; Illusion of Normality; Illusion of Normality |
| 73 | needs primitive: d100 modifier on grappling-related and fine-manipulation tests | 3 | Tentacle-like Arm; Tentacle-like Arm; Tentacle-like Arm |
| 74 | needs primitive: d100 test modifier against one source (Toughness Tests against gas, +30, failed results re-rolled) | 3 | Respirator/Gas Mask; Respirator/Gas Mask; Respirator/Gas Mask |
| 75 | needs primitive: extra limb wielding an additional weapon (Prehensile Tail) | 3 | Prehensile Tail; Prehensile Tail; Prehensile Tail |
| 76 | needs primitive: gaze that holds the target without actions while maintained (Will Power Test each round) | 3 | Hypnotic Gaze; Hypnotic Gaze; Hypnotic Gaze |
| 77 | needs primitive: grants another mutation (Regeneration) | 3 | Regeneration; Regeneration; Regeneration |
| 78 | needs primitive: hallucinogen grenade effects on the user in combat (given by another row) | 3 | Obscura; Obscura; Obscura |
| 79 | needs primitive: immunity to Stunning and to Characteristic penalties from Damage and Critical Damage for 3d10 Rounds (drug), then -20 Strength, Toughness and Agility Tests for an hour | 3 | Stimm; Stimm; Stimm |
| 80 | needs primitive: lost limb effects (WFRP p.134), rolled location | 3 | Limb Loss; Limb Loss; Limb Loss |
| 81 | needs primitive: obeys spoken commands of any spellcaster (Intelligence falls to 0) | 3 | Mindless; Mindless; Mindless |
| 82 | needs primitive: off-hand Parry (Balanced) | 3 | Buckler; Main Gauche; Sword-breaker |
| 83 | needs primitive: one-handed firing penalty for Basic weapons (-20), which the glove removes | 3 | Recoil Gloves; Recoil Gloves; Recoil Glove |
| 84 | needs primitive: remote-detonated collar (kills the wearer, 1d10 Explosive Damage within 3 m) | 3 | Explosive collar; Explosive Collar & Controller; Explosive Collar |
| 85 | needs primitive: rolled sense loss with automatic test failures (Sensory Loss table) | 3 | Sensory Loss; Sensory Loss; Sensory Loss |
| 86 | needs primitive: skill, utility or out-of-combat benefit (+20 Toughness Tests against extreme environments) | 3 | Survival Suit; Survival Suit; Survival Suit |
| 87 | needs primitive: skill, utility or out-of-combat benefit (-10% fine manipulation Tests) | 3 | Tentacle Fingers; Tentacle Fingers; Tentacle Fingers |
| 88 | needs primitive: skill, utility or out-of-combat benefit (proximity alarm with Perception 75, set by a Tech-Use Test) | 3 | Screamer; Screamer; Screamer |
| 89 | source: Fear points cell not a single number (1/2/3); its Characteristic table is not in the export text | 3 | Growth; Growth; Growth |
| 90 | source: rule given in another chapter (Daemonic Familiars, Chapter XVII) | 3 | Nurgling Familiar; Familiar; Familiar |
| 91 | source: weapon quality cell not a known quality | 3 | Bone Maul; Improvised; Anguish |
| 92 | needs converter: GM-chosen creature fused onto the bearer (random roll table) | 2 | Crossbreed; Crossbreed |
| 93 | needs converter: characteristic chosen by the player (Weapon Skill or Ballistic Skill +1d10% per gain) | 2 | Weapon Master; Weapon Master |
| 94 | needs converter: characteristic divided by a factor (S and T divided by four) | 2 | Puny; Puny |
| 95 | needs converter: characteristic halved and two acting twins | 2 | Vestigial/Parasitic Twin; Vestigial/Parasitic Twin |
| 96 | needs converter: characteristic halved, averaged or set to a value | 2 | Cyclops; Cyclops |
| 97 | needs converter: gear row with Armour Points on all locations (2) and d100 test modifiers (+10 Concealment and Silent Move), plus invisibility to infra-red sight and Dark Sight | 2 | Synskin; Synskin |
| 98 | needs converter: gear row with Armour Points on unarmoured locations (2) and a d100 test modifier (+10 Stealth), plus invisibility to infra-red sight and Dark Sight | 2 | Synskin; Synskin |
| 99 | needs converter: implant Armour Points on one location (Body) added to worn armour, and the Sprint Talent | 2 | Bionic Heart; Bionic Heart |
| 100 | needs converter: implant Armour Points on one location (Head) added to worn armour | 2 | Cranial Armour; Cranial Armour |
| 101 | needs converter: natural attack with a weapon quality (Armour Piercing) and a ban on two-handed weapons | 2 | Beweaponed Extremities; Beweaponed Extremities |
| 102 | needs converter: one gear row with a d100 test modifier and a weapon (+20 Strength Tests, club 1d5+2 I, Primitive) | 2 | Manipulator Mechadendrite; Manipulator Mechadendrite |
| 103 | needs converter: random roll table in the effect (1d10 transformation, Replacement Legs) | 2 | Mechanoid; Mechanoid |
| 104 | needs converter: random roll table in the effect (disease) | 2 | Plague Bearer; Plague Bearer |
| 105 | needs converter: random roll table in the effect (donor creature) and WFRP secondary characteristic (Movement) | 2 | Centauroid; Centauroid |
| 106 | needs converter: repeat-gain table for a natural attack (the granted Horns mutation) | 2 | Horns of Nurgle; Horns of Slaanesh |
| 107 | needs converter: unarmed damage change (SB-2) and a natural ranged attack | 2 | Thorns; Thorns |
| 108 | needs primitive: Dark Sight trait (Good Craftsmanship: immune to photon flash grenades) | 2 | Photo-visors/Photo-contacts; Photo-Visors/Contacts |
| 109 | needs primitive: Fatigue levels (no Fatigue from Luminen Capacitors while charged) | 2 | Internal Reservoir; Internal Reservoir |
| 110 | needs primitive: Fear or Terror (Frightening Talent) | 2 | Face of a Keeper of Secrets; Face of a Lord of Change |
| 111 | needs primitive: Fear or Terror Tests replaced by a random 1d10 x 2-yard move | 2 | Trance; Trance |
| 112 | needs primitive: Impact only in the first round (Tiring) | 2 | White Wolf Hammer; Morning Star |
| 113 | needs primitive: Intelligence Test before each action that needs thought | 2 | Pin Head; Pin Head |
| 114 | needs primitive: Stinking Drunk condition, always on (WFRP core p.115) | 2 | Addiction; Addiction |
| 115 | needs primitive: WFRP critical value modifier | 2 | Long Neck; Long Neck |
| 116 | needs primitive: WFRP damage effect | 2 | Blood Substitution; Blood Substitution |
| 117 | needs primitive: WFRP initiative modifier | 2 | Eyestalks; Eyestalks |
| 118 | needs primitive: WFRP secondary characteristic (Magic +1) | 2 | Malign Sorcerer; Malign Sorcerer |
| 119 | needs primitive: WFRP secondary characteristic (Movement halved) | 2 | Trails of Slime; Trails of Slime |
| 120 | needs primitive: WFRP secondary characteristic (Movement) and loss of weapon use | 2 | Quadruped/Biped; Quadruped/Biped |
| 121 | needs primitive: WFRP secondary characteristic (Wounds +2 per gain) | 2 | Chaos Organ; Chaos Organ |
| 122 | needs primitive: WFRP secondary characteristic (Wounds halved) | 2 | Crystalline Body; Crystalline Body |
| 123 | needs primitive: WFRP talent grant (Frenzy on a failed Will Power Test on meeting anyone) | 2 | Manic Fighter; Manic Fighter |
| 124 | needs primitive: WFRP talent grant (Frenzy on meeting a rolled hated subject) | 2 | Irrational Hatred; Irrational Hatred |
| 125 | needs primitive: WFRP talent grant (Frenzy) | 2 | Frenzy; Frenzy |
| 126 | needs primitive: Will Power Test before each melee attack (Cowardice) | 2 | Cowardice; Cowardice |
| 127 | needs primitive: alternate profile swapped on a failed Will Power Test | 2 | Chaos Were; Chaos Were |
| 128 | needs primitive: armour restriction (no helmet except Chaos Armour) | 2 | Mane of Hair; Mane of Hair |
| 129 | needs primitive: armour that replaces worn armour, fire and cold immunity and double electricity Wounds | 2 | Metal Body; Metal Body |
| 130 | needs primitive: attack only against stationary targets | 2 | Lascutter; Lascutter |
| 131 | needs primitive: banishment on a failed Will Power Test (a round wounded in melee without wounding back) | 2 | Dimensional Instability; Dimensional Instability |
| 132 | needs primitive: bearer becomes a Chaos Spawn NPC; granted Chaos Spawn followers | 2 | Chaos Spawn; Chaos Spawn |
| 133 | needs primitive: bonus damage against daemons (Holy) | 2 | Daemon Pike; Ecclesiarchy Corsesque |
| 134 | needs primitive: critical value modifier (Precise) on a Natural Weapons attack | 2 | Pincer Hand; Pincer Hand |
| 135 | needs primitive: d100 Weapon Skill and Ballistic Skill Test penalty (-20%) for 1d10/5 weeks, and two-handed weapons only when seated | 2 | Upside-down; Upside-down |
| 136 | needs primitive: d100 attack test penalty against a stationary wearer (-30 Ballistic Skill) | 2 | Chameleoline Cloak; Cameleoline Cloak |
| 137 | needs primitive: d100 bonus on Will Power Tests against magic (+20%) | 2 | Magic Resistant; Magic Resistant |
| 138 | needs primitive: d100 penalty on opponents' melee Weapon Skill Tests (-10%) | 2 | Cloud of Flies; Cloud of Flies |
| 139 | needs primitive: d100 penalty on opponents' melee Weapon Skill Tests and catching fire on a natural-weapon hit (Fire, WFRP core p.136) | 2 | Burning Body; Burning Body |
| 140 | needs primitive: d100 penalty on the Weapon Skill Tests of everyone within 2 yards (-5%) | 2 | Foul Stench; Foul Stench |
| 141 | needs primitive: daily blood need with Characteristic loss (out of combat); export text runs into Uncontrollable Flatulence | 2 | Vampire; Vampire |
| 142 | needs primitive: death or Chaos Spawn at 0% Toughness or Fellowship (repeat-gain characteristic loss) | 2 | Rotting Flesh; Rotting Flesh |
| 143 | needs primitive: disease (The Galloping Trots, spread through touched food) | 2 | Foetid Touch; Foetid Touch |
| 144 | needs primitive: divination or information (telepathic message and surface-thought reading by Will Power Tests, with Insanity Points) | 2 | Telepathy; Telepathy |
| 145 | needs primitive: drug granting a random psychic power (Spook) | 2 | Spook; Spook |
| 146 | needs primitive: duplicate character splitting off half the Wounds | 2 | Duplication; Duplication |
| 147 | needs primitive: ending every ongoing drug, toxin and gas effect (de-tox), with Stunned for 1d10 minus Toughness Bonus Rounds | 2 | De-Tox; De-tox |
| 148 | needs primitive: extra damage on Righteous Fury (Volatile) | 2 | Astartes Plasma Gun (Ragefire); Astartes Plasma Pistol |
| 149 | needs primitive: extra melee attack as a Reaction (manipulator mechadendrite 1d10+2 I), with +20 Strength Tests | 2 | Manipulator Mechadendrite; Manipulator Mechadendrite |
| 150 | needs primitive: extra ranged attack as a Free Action (linked weapon) | 2 | MIU Weapon Interface; MIU Weapon Interface |
| 151 | needs primitive: extra ranged attack as a Reaction (mechadendrite Compact pistol) | 2 | Ballistic Mechadendrite; Ballistic Mechadendrite |
| 152 | needs primitive: extra ranged attack as a Reaction (mechadendrite laspistol, Compact) | 2 | Ballistic Mechadendrite; Ballistic Mechadendrite |
| 153 | needs primitive: gaze attack with a lasting d100 test penalty (Will Power Test or -10% to all tests) | 2 | Evil Eye; Evil Eye |
| 154 | needs primitive: granted companion, steed, item or death effect | 2 | Chaos Hounds; Collar of Khorne |
| 155 | needs primitive: grants another mutation (random roll) | 2 | Mark of Nurgle; Mark of Slaanesh |
| 156 | needs primitive: immunity to inhaled toxic gases | 2 | Respiratory Filter Implant; Respiratory Filter Implant |
| 157 | needs primitive: immunity to spells of named WFRP lores (Petty, Lesser, Arcane Lore) | 2 | Magic Immune; Magic Immune |
| 158 | needs primitive: invisibility with a per-round Toughness Test and Wound loss | 2 | Invisibility; Invisibility |
| 159 | needs primitive: lost action on a failed Toughness Test for a melee attacker who hits the bearer (breathing creatures only) | 2 | Spores; Spores |
| 160 | needs primitive: machine disruption field (Haywire) | 2 | Static Repeater; Haywire Rifle |
| 161 | needs primitive: minimum damage die (Proven) | 2 | Hell Hammer Lascannon; Cavalry Spear |
| 162 | needs primitive: one-handed recoil penalty on the attack test (-10 Ballistic Skill unless fired two-handed or with a Recoil Glove) | 2 | Hand Cannon; Hand Cannon |
| 163 | needs primitive: per-location armour points | 2 | Iron-hard Skin; Iron-hard Skin |
| 164 | needs primitive: per-location armour restriction (no Body armour) | 2 | Hunchback; Hunchback |
| 165 | needs primitive: per-round Agility Test for engaged opponents or a Damage 1 hit | 2 | Long Spines; Long Spines |
| 166 | needs primitive: poison on a damaging natural attack (Toughness Test or death after Toughness Bonus rounds) | 2 | Scorpion Tail; Scorpion Tail |
| 167 | needs primitive: psychic nullification as a Reaction (Focus Power Test, -10 per degree on the enemy's test), with +5 Focus Power Tests | 2 | Psychic Hood; Psychic Hood |
| 168 | needs primitive: pull an unsecured metal object to hand at range (Willpower test, 20 m) | 2 | Ferric Lure Implants; Ferric Lure Implants |
| 169 | needs primitive: ranged attacks against a stationary wearer count one range bracket further (cameleoline) | 2 | Cameleoline Combat Armour; Cameleoline Cloak |
| 170 | needs primitive: rolled gas cloud (small template, drifting, 1d10/2 rounds) released when attacked or testing Fear | 2 | Uncontrollable Flatulence; Uncontrollable Flatulence |
| 171 | needs primitive: rolled melee reach extension (1d10 x 2 yards per round, hits only the arms) | 2 | Elastic Limbs; Elastic Limbs |
| 172 | needs primitive: senses, climbing or non-combat movement (+30 Climb Tests descending a vertical surface, cannot fall on a failure) | 2 | Clip Harness/Drop Harness; Clip/Drop Harness |
| 173 | needs primitive: senses, climbing or non-combat movement (hover 20-30 cm and slowed falls (falling Damage 1d10+3 I)) | 2 | Maglev Coils; Maglev Coils |
| 174 | needs primitive: senses, climbing or non-combat movement (leap distance from Movement and Strength Bonus) | 2 | Powerful Legs; Powerful Legs |
| 175 | needs primitive: situational d100 test modifier (sight-based Perception) and hit locations (Head hits count as Body) | 2 | Headless; Headless |
| 176 | needs primitive: situational d100 test modifier (vision-based Perception Tests); the export text stops mid-sentence at its repeat-gain rule | 2 | Additional Eye; Additional Eye |
| 177 | needs primitive: skill, utility or out-of-combat benefit (+10 Common Lore, Inquiry or Tech-Use Tests while connected) | 2 | Interface Port; Interface Port |
| 178 | needs primitive: skill, utility or out-of-combat benefit (+10 Trade (Remembrancer) and leveraged social Tests, Total Recall talent) | 2 | Memorance Implant; Memorance Implant |
| 179 | needs primitive: skill, utility or out-of-combat benefit (+10% scent Perception Tests, Follow Trails Skill) | 2 | Long Nose; Long Nose |
| 180 | needs primitive: skill, utility or out-of-combat benefit (+20 Medicae or Perception Tests to diagnose an ailment) | 2 | Diagnostor; Diagnostor |
| 181 | needs primitive: skill, utility or out-of-combat benefit (Follow Trail Skill) | 2 | Snout; Snout |
| 182 | needs primitive: splitting into 1d10 duplicates (granted companions) | 2 | Multiplication; Multiplication |
| 183 | needs primitive: telekinetic object handling (Will Power Test each round, 10 yards, at half WS, BS, S and Ag) | 2 | Telekinesis; Telekinesis |
| 184 | needs primitive: teleport in line of sight (24 yards, Will Power Test, Full Action) with mishap scatter | 2 | Teleport; Teleport |
| 185 | needs primitive: vanishing from the fight on a rolled 10 (1d10 rounds), rolled Controllable or Uncontrollable form | 2 | Temporal Instability; Temporal Instability |
| 186 | needs primitive: vehicle-mounted weapon | 2 | Hellstrike Missiles; Hunter-Killer Missile |
| 187 | needs primitive: weapon jam (immunity for one clip, or unjams a Jammed weapon) | 2 | Sacred Machine Oil; Sacred Unguents |
| 188 | source: no combat rule in the text (healer's kit contents only) | 2 | Feral Healer’s Kit; Feudal Healer’s Kit |
| 189 | source: quality cell holds other columns (OCR) | 2 | Shotcannon; Ryza-pattern Plasma Gun |
| 190 | needs converter: bundle of other items' benefits (preysense goggles, rebreather, photo-visor, vox-caster, micro-bead) by Craftsmanship | 1 | Helmet Augmentations |
| 191 | needs converter: cloak Armour Points on one location (Body, Primitive) added to worn armour | 1 | Braid Cloak |
| 192 | needs converter: demolition charge blast sized by the charge's weight (3d10 Explosive plus 1d10 per kg, 5 m radius per kg) | 1 | Demolition Charge |
| 193 | needs converter: gear row with per-location Armour Points (Head 4; Body, Arms and Legs 3) and a d100 test modifier (-10 Agility Tests); the export text stops mid-sentence | 1 | Void Suit (Selenite-pattern) |
| 194 | needs converter: implant Armour Points on Arms, Body and Legs (+2) added to worn armour | 1 | Subskin Armour |
| 195 | needs converter: implant Armour Points on locations (Arms, Body, Legs) added to worn armour | 1 | Subskin Armour |
| 196 | needs converter: implant Armour Points on one location (Head) added to worn armour, and Craftsmanship variants (Poor -1 Intelligence, Good -1 to head Critical Effects) | 1 | Cranial Armour |
| 197 | needs converter: mutation Armour Points on one location (Head) merged into the bearer's armour record | 1 | Face of a Juggernaut |
| 198 | needs converter: mutation states two attacks (Natural Weapons bite and a 12-yard fire ball of three Damage 3 hits) | 1 | Flaming Arm |
| 199 | needs converter: one gear row with a d100 test modifier and an improvised weapon (+10 Climb Tests; basic improvised weapon) | 1 | Spine Pick |
| 200 | needs converter: one gear row with d100 test modifiers and an improvised weapon (+10 Medicae, chainscalpel 1d5 R), the recovered text stops mid-sentence | 1 | Medicae/Torture Mechadendrite |
| 201 | needs converter: per-mission choice of Digital Flamer, Laser or Melta (Deathwatch core p.153) fitted to a bionic arm | 1 | Digital Housing |
| 202 | needs converter: placed trap (area entry trigger: 1d10 Rending Damage and Immobilised, Difficult Strength Test to escape) | 1 | Mantrap |
| 203 | needs converter: player-distributed characteristic points (1d10 total, at most half in one) | 1 | Might of Chaos |
| 204 | needs converter: weapon damage type not stated (1d5+2 plus SB, Pen 2) and Craftsmanship variants | 1 | Blade-tines |
| 205 | needs converter: weapon upgrade applied to another weapon's profile (+2 Damage, +3 Pen, loses Primitive, +10 Weapon Skill Tests) | 1 | Lathe Blade |
| 206 | needs primitive: 40K Flyer (18) movement trait and jump movement (jump pack) | 1 | Wings of the Raven |
| 207 | needs primitive: 40K Roleplay talent grant (Bulging Biceps, Iron Jaw) and unarmed damage bonus (+2) | 1 | Skeletal Petrifaction |
| 208 | needs primitive: 40K Roleplay talent grant (Fearless, on a Difficult Willpower Test after infection), with 1d10+10 Insanity Points on failure and -1d10 Fellowship | 1 | The Tears of the Dragon |
| 209 | needs primitive: 40K Roleplay talent or trait grant | 1 | Augmented Senses |
| 210 | needs primitive: 40K Roleplay talent or trait grant (Dark Sight), immunity to photon flash, re-roll of failed Perception Tests | 1 | Vindicare Spy Mask |
| 211 | needs primitive: 40K Roleplay talent or trait grant (Heightened Senses, Dark Sight) | 1 | Advanced Helmet Systems |
| 212 | needs primitive: Armour Penetration reduction on incoming attacks (counts as an Adamantine Mantle) and immunity to catching fire | 1 | Salamanders’ Mantle |
| 213 | needs primitive: Armour Points against one damage source (6 AP on the Legs versus corrosives) | 1 | Slither Boots |
| 214 | needs primitive: Bewilder condition on a failed Toughness Test after a lick attack (1d10 hours) | 1 | Face of a Fiend |
| 215 | needs primitive: Blood Loss (d100 critical effect) and the Medicae Test to staunch it (+30) | 1 | Field Suture |
| 216 | needs primitive: Blood Loss (d100 critical effect) staunched without a Test | 1 | Polygum |
| 217 | needs primitive: Blood Loss (d100 critical effect) stopped as a Full Action | 1 | Synth-Skin |
| 218 | needs primitive: Blood Loss (d100 critical effect) stopped as a Full Action, with +10 Medicae Tests against disease and fever | 1 | Sour Mud |
| 219 | needs primitive: Blood Loss condition (Medicae test difficulty) | 1 | Cast Spray |
| 220 | needs primitive: Charge movement bonus (Willpower Bonus) and +10 Weapon Skill on a Charge for Khorne-dedicated allies who see the totem | 1 | Skull Totem |
| 221 | needs primitive: Corruption Points (1d10 within 25 m) and a summoned-shade table; the export text begins mid-entry | 1 | Umbrae |
| 222 | needs primitive: Dark Sight trait and immunity to photon flash grenades | 1 | Interkeratic Implants |
| 223 | needs primitive: Deathwatch Cohesion and Squad Mode | 1 | Blood of Heroes |
| 224 | needs primitive: Deathwatch Cohesion and Squad Mode (+5 Ballistic Skill Tests in Squad Mode) | 1 | Astartes Signum |
| 225 | needs primitive: Die Hard talent and a d100 test modifier against toxins, disease and radiation (+10, Good: +20 and Regeneration) | 1 | Hermetic Infusion |
| 226 | needs primitive: Fate Point recovery (8-10 on 1d10) within 20 m, barred above 20 Corruption Points | 1 | Simulacrum Imperialis |
| 227 | needs primitive: Fatigue levels (1d5 on a failed Ordinary Willpower Test at activation) and Unnatural Senses (50 m), with +30 Awareness Tests; the export text stops mid-sentence | 1 | Sentinel Array |
| 228 | needs primitive: Fatigue levels (Full Action horn, Opposed Difficult Willpower Test for foes sanctified against Chaos) | 1 | Horn of Chaos |
| 229 | needs primitive: Fatigue levels (removed by a +10 Toughness Test drawing on a power source) | 1 | Flesh Replenishment |
| 230 | needs primitive: Fatigue levels (removes all, immunity for 2d10 Rounds, then 1d5 levels) | 1 | Kick |
| 231 | needs primitive: Fatigue levels and unconsciousness (wakes an unconscious character, Fatigue reduced to Toughness Bonus) | 1 | Resuscitex |
| 232 | needs primitive: Fear or Terror (Fear (1) trait as a Half Action on a Difficult Willpower Test), with +20 Charm, Deceive and Intimidate Tests for a Psyker | 1 | Tarnor Mimic-Mask |
| 233 | needs primitive: Fear or Terror (Fear Rating 1), with Astartes Jump Pack movement and +10 Command Tests | 1 | Winged Jump Pack |
| 234 | needs primitive: Fear trait (Fear Rating 1, cumulative with other sources) | 1 | Death Mask |
| 235 | needs primitive: Fear trait and Unnatural Weapon Skill trait (Skull Mask) | 1 | Skull Mask of Ang’grath |
| 236 | needs primitive: Focus Power and Ritual test difficulty aura (20 m) and Psychic Phenomena roll modifier | 1 | Q’Sal Crystal Spire |
| 237 | needs primitive: Hatred and Frenzy triggered in Imperial servants who find it, with +20 Charm Tests with fellow Heretics | 1 | Unholy Icon |
| 238 | needs primitive: Machine (4) and Regeneration traits, with Weapon Skill, Ballistic Skill and Agility halved and +5 to Critical Effects against the bearer | 1 | The Rite of Setesh |
| 239 | needs primitive: Machine trait with Armour Points equal to the times the upgrade is taken | 1 | Mechanicus Assimilation |
| 240 | needs primitive: Perils of the Warp roll adjusted by up to 10 (White Scars Librarian) | 1 | Totem of Subetai |
| 241 | needs primitive: Preysense sight (vision mode) beside the helmet's Head Armour Points | 1 | Diagnostor Helmet |
| 242 | needs primitive: Psy Rating increase (+2 for 1d5+1 minutes) and Psychic Phenomena roll modifier | 1 | Geist |
| 243 | needs primitive: Psy Rating reduction (-4) and Blind and Deaf conditions, with -40 Invocation Tests | 1 | Witch Cage |
| 244 | needs primitive: Regeneration (5) trait and immunity to Fatigue, with temporary Toughness damage per mission | 1 | The Heart of Iron |
| 245 | needs primitive: Regeneration trait (rule in the core rulebook) | 1 | Sweetmeats |
| 246 | needs primitive: Resistance (Psychic Powers) talent for Willpower Bonus hours (drug), with -30 Perception Tests | 1 | Glimmerdust |
| 247 | needs primitive: Shocking effect on a melee attacker who hits the wearer with a conductive weapon | 1 | Shock Carapace |
| 248 | needs primitive: Toughness Bonus +1 on the Body location and the Sprint Talent (Exceptional craftsmanship) | 1 | Bionic Heart |
| 249 | needs primitive: Unnatural Agility and Unnatural Speed traits for 1d10 Rounds (dilation field), with -10 WS and BS on the first and last Turn | 1 | Dilation Field |
| 250 | needs primitive: Unnatural Ballistic Skill trait toggled as a Half Action | 1 | Ocular Sight |
| 251 | needs primitive: Unnatural Characteristic trait (Unnatural Strength 1; Best Craftsmanship 4 with -10 Agility Tests) | 1 | Synthmuscle |
| 252 | needs primitive: Unnatural Strength trait | 1 | Synthmuscle |
| 253 | needs primitive: WFRP Flier or Hoverer movement (Hoverer Trait) | 1 | Walk as the Wind |
| 254 | needs primitive: WFRP secondary characteristic (Magic +1 per gain) | 1 | Gift of Magic |
| 255 | needs primitive: WFRP talent grant (Frenzy) and forced Frenzy on adjacent creatures (1d10 rounds) | 1 | Musk of Hate |
| 256 | needs primitive: Will Power Test for melee opponents or -10% on their Weapon Skill Tests against the bearer | 1 | Withering Gaze |
| 257 | needs primitive: Willpower test aura on melee opponents (no actions on failure, reactions kept, ends once passed) | 1 | Beguiling Gem |
| 258 | needs primitive: Willpower test whose degrees grant melee Damage re-roll, Zealous Hatred and Penetration to self and allies | 1 | Talisman of Burning Blood |
| 259 | needs primitive: Wounds healing on the d100 sheet (2 Damage a day, always Lightly Damaged) | 1 | Autosanguine |
| 260 | needs primitive: Wounds healing on the d100 sheet (2 Damage a day, always Lightly Wounded) | 1 | Black Blood |
| 261 | needs primitive: Wounds healing on the d100 sheet (first aid doubled, Lightly Damaged threshold 3 x Toughness Bonus) | 1 | Narthecium |
| 262 | needs primitive: ammunition modifying the loaded weapon's profile (half range, Pen +2, Tearing, knock-down test) | 1 | Hyper-Density Penetrators |
| 263 | needs primitive: area burst (4 m radius) of Energy Damage reduced by Willpower Bonus instead of TB and Armour | 1 | Bloodskull Pendant |
| 264 | needs primitive: area that bars missile weapons (sandstorm, 100-yard diameter, -20% Perception Tests inside) | 1 | Call Sandstorm |
| 265 | needs primitive: area weapon (Shrapnel) | 1 | Blunderbuss |
| 266 | needs primitive: armour Agility penalty (-10), immunity to Flame weapons and AP 10 against Energy weapons | 1 | Augmetic Engine-Plate |
| 267 | needs primitive: armour Strength bonus (+20) and size increase by one step | 1 | Power Armour |
| 268 | needs primitive: armour Strength bonus (+20, light power armour +10) and size increase by one step | 1 | Power Armour |
| 269 | needs primitive: armour doubled against fire, acids and corrosives | 1 | Volcanis Shroud |
| 270 | needs primitive: armour side rule in its text | 1 | Hide Armour |
| 271 | needs primitive: armour that counts against psychic force, warp energy and Warp Weapon attacks | 1 | Sanctif ed Chain Coat |
| 272 | needs primitive: aura (WP Bonus x10 m) halving sonic Damage, with a Willpower test each turn against -10 to all Tests | 1 | Icon of Silence |
| 273 | needs primitive: aura forcing a Willpower test that lowers Psy Rating per degree of failure | 1 | Talisman of Tzeentch |
| 274 | needs primitive: banner aura for allies dedicated to Slaanesh (re-roll failed Willpower Tests, Damage taken -1) | 1 | Rapturous Standard |
| 275 | needs primitive: characteristic Damage from a drug (1d5 Intelligence, Perception and Willpower) | 1 | Haze |
| 276 | needs primitive: characteristic gain on taking Damage (+1d5 Agility each time, Fatigue after the fight) | 1 | Pendant of Slaanesh |
| 277 | needs primitive: compelled approach and hold (Will Power Test, 8 yards, +2 yards per gain) | 1 | Musk |
| 278 | needs primitive: d100 Evasion bonus scaled by degrees of success on a Willpower Test (+10 per degree, Free Action, until the next Turn) | 1 | Golden Eye of Tzeentch |
| 279 | needs primitive: d100 Parry and Dodge modifier (Slow) | 1 | Claymore |
| 280 | needs primitive: d100 Parry test modifier (Unbalanced) (melee 1d10+2 I or R, Primitive) | 1 | Axe-Rake |
| 281 | needs primitive: d100 Parry test modifier (counts as a Staff: Balanced) | 1 | Dialogous Staff |
| 282 | needs primitive: d100 Parry test modifier (counts as an Axe: Unbalanced) | 1 | Sarissa |
| 283 | needs primitive: d100 attack bonus granted to another character (Half Action, +20 Ballistic Skill with an Indirect weapon) | 1 | Hand-Held Targeter |
| 284 | needs primitive: d100 attack test penalty against the wearer (range-dependent) | 1 | Masking Screen |
| 285 | needs primitive: d100 attack test penalty against the wearer while it moves (-30) | 1 | Holo-Armour |
| 286 | needs primitive: d100 attack test penalty for melee attackers (-5 Weapon Skill, foes immune to Fear excepted), with +10 Intimidation and -10 Stealth Tests | 1 | Trophy Rack |
| 287 | needs primitive: d100 penalty on opponents' melee Weapon Skill Tests (-10% per gain) and no natural healing | 1 | Hide of Nurgle |
| 288 | needs primitive: d100 test bonus against catching fire (+10), and the text sets aside the Primitive armour rule | 1 | Scale Armour |
| 289 | needs primitive: d100 test bonus against the Concussive quality (+10) | 1 | Talax Hide Armour |
| 290 | needs primitive: d100 test bonus against toxins and diseases (+20) and olfactory Fear Tests (+10) | 1 | Hospitaller Carapace |
| 291 | needs primitive: d100 test bonus triggered by dealing or taking a Wound (+10% S, T, WP for 1d10 rounds) | 1 | Sadomasochist |
| 292 | needs primitive: d100 test modifier against one source (Toughness Tests against sonic and Concussive effects) | 1 | Deadspace Earpiece |
| 293 | needs primitive: d100 test modifier against one source (Willpower Tests to resist Fear, Charm, Intimidation and social manipulation, +10) | 1 | Cilice |
| 294 | needs primitive: d100 test modifier against one source (tests to resist Fear and Pinning, +10) with -10 Perception for 1d10 hours | 1 | Halo |
| 295 | needs primitive: d100 test modifier in darkness (+30 Concealment) and Fatigue levels (Toughness Test per hour of exertion) | 1 | Night Cloak |
| 296 | needs primitive: daemon weapon qualities (Aetheric Render, Heart Seeker) | 1 | Hesht |
| 297 | needs primitive: daemon weapon qualities (Daemon Hater, Sin of Righteousness) | 1 | Mace of Judgement |
| 298 | needs primitive: daemon weapon qualities (Hell Spite, Life Bane, Demand for Blood) | 1 | Gore Thirster |
| 299 | needs primitive: daemon weapon qualities (Null, Incandescent Blast) | 1 | Sceptre of a Thousand Moons |
| 300 | needs primitive: daemon weapon qualities (Void Chill, Dark Fire, Warp Touched, Light Eater) | 1 | Midnight |
| 301 | needs primitive: damage bonus only in the first round of melee, by wielder race (Orc Choppa) | 1 | Orc Choppa |
| 302 | needs primitive: damage die cap (Primitive X) (fires as a single-shot crossbow) | 1 | Grapnel & Line |
| 303 | needs primitive: damage reduction against one source (blocks 6 Damage from a psychic power, +6 Armour Points on its location against daemonic attacks, force weapons and warp energy), and Corruption Points blocked | 1 | Immateria Ward |
| 304 | needs primitive: damage that ignores Toughness Bonus (3 points) | 1 | Fire Lance |
| 305 | needs primitive: disease (Neiglish Rot) | 1 | Neiglish Rot |
| 306 | needs primitive: disease (Neiglish Rot, from stepping in the slime trail) | 1 | Trail of Slime |
| 307 | needs primitive: disease (rolled plague) | 1 | Plague |
| 308 | needs primitive: disguised appearance (+10 Disguise Tests; Good Craftsmanship +20, Poor costs a Fatigue level per change) | 1 | Twitch-mask |
| 309 | needs primitive: drug doses (self-injection as a Half Action) | 1 | Chem Injector |
| 310 | needs primitive: drug granting Unnatural Perception, Strength and Toughness (x2) for 1d5 rounds, with permanent characteristic loss | 1 | Barrage |
| 311 | needs primitive: drug granting Unnatural Strength and Toughness (5) for TB rounds, then characteristic Damage and Stunned | 1 | Barrage |
| 312 | needs primitive: drug granting talents and Unnatural Agility and Willpower (1) for TB rounds, then Toughness Damage | 1 | Barkweed Juice |
| 313 | needs primitive: drug imposing -1d10 Perception and Willpower, with a Toughness Test against unconsciousness | 1 | Glimmer |
| 314 | needs primitive: drug imposing -20 on all Tests, then sleep and Insanity Points | 1 | Night Dust |
| 315 | needs primitive: drug side effect of 1d5 Energy Damage with Toxic (3) ignoring Armour, and a +30 bonus to performing a Curse | 1 | Cursewine |
| 316 | needs primitive: dust form (Ethereal and Hoverer Traits, once per day) | 1 | Dust to Dust |
| 317 | needs primitive: ends ongoing drug, toxin and gas effects (the dose also Stuns for 1d10 minus Toughness Bonus Rounds) | 1 | De-Tox |
| 318 | needs primitive: ends ongoing drug, toxin and gas effects, then immunity to them for 1d10 Rounds | 1 | De-Tox |
| 319 | needs primitive: extra limb attack as a Reaction (2d10+14 I, Pen 10, Strength 75 with Unnatural Strength x2) | 1 | Astartes Servo-Arm |
| 320 | needs primitive: extra limb attack as a Reaction (2d10+14 I, Pen 10, fixed Strength 75 with Unnatural Strength +7) | 1 | Servo-Arm |
| 321 | needs primitive: extra limb carrying a weapon (breacher) | 1 | Mining Helot Augmetics |
| 322 | needs primitive: firing into melee without penalty or hits on loaded allies | 1 | Spoor Targeter |
| 323 | needs primitive: full Wounds, Fatigue and Critical Damage restoration as a Full Action for a Fate Point | 1 | Blood Chalice |
| 324 | needs primitive: granted Chaos Weapon with rolled properties (Chapter XIV) | 1 | Chaos Weapon |
| 325 | needs primitive: granted companions (1d10 Nurglings per gain join melee; profile in Chapter XVIII) | 1 | Nurgling Infestation |
| 326 | needs primitive: granted daemonic steed (Chapter XVIII) | 1 | Daemon Steed |
| 327 | needs primitive: granted magic item holding a GM-chosen spell (Casting Roll of three dice) | 1 | Magic of Tzeentch |
| 328 | needs primitive: granted steed (Chaos Steed, Table 13-2) | 1 | Chaos Steed |
| 329 | needs primitive: grants 1d10/2 further mutations (random roll) | 1 | Mark of Tzeentch |
| 330 | needs primitive: grants another Gift's effect (Sadist-Masochist) to whoever drinks, for 1d10 rounds | 1 | Curious Eruptions |
| 331 | needs primitive: grants another mutation (Poisonous Bite) | 1 | Face of a Fleshhound |
| 332 | needs primitive: grants another mutation (Poisonous Bite) and the Unsettling Talent | 1 | Face of a Bloodletter |
| 333 | needs primitive: grants another mutation and a suit of Chaos Armour (Chapter XIV) | 1 | Mark of Khorne |
| 334 | needs primitive: grapple on a ranged hit, with a Strength-Test drag (6 yards) | 1 | Ensnaring Tongue |
| 335 | needs primitive: ignore mundane armour (Warp Weapon) | 1 | Fang Dagger |
| 336 | needs primitive: immunity to Disarm and extra Initiative Test dice per further gain | 1 | Weapon Hand |
| 337 | needs primitive: immunity to Fatigue, Stunning and non-lethal Critical effects, and a soul-charged psychosonic blast; the export text stops mid-sentence | 1 | Shrieking Soul |
| 338 | needs primitive: immunity to Stunned and Pinning with Fatigue ignored for 3d10 minutes (drug), and +30 Willpower Tests | 1 | Manic |
| 339 | needs primitive: improvised explosive (1d10 E per kg, Blast radius by kilograms, catch fire) | 1 | Promethium |
| 340 | needs primitive: limb amputation removing the limb's Critical effects and healing 1d5 Wounds (Hard Medicae Test) | 1 | Hospitaller Medicae Tools |
| 341 | needs primitive: living weapon (Living Weapon) | 1 | Snappa Gun |
| 342 | needs primitive: negates the Force quality of weapons used against the wearer | 1 | Obsidian Armour |
| 343 | needs primitive: opposed test removing psychic powers per degree of success | 1 | Vortex Pendant |
| 344 | needs primitive: paralysis on a failed Toughness Test after a natural-weapon hit (1d10 rounds), Unsettling Talent | 1 | Face of a Beast |
| 345 | needs primitive: percentile hit negation (Protection Rating 30, 60 against psychic attacks) with overload roll (01-05), and the Psychic Hood it counts as | 1 | Crown of Prospero |
| 346 | needs primitive: placed demolition charge (melta bomb Damage over about a minute) | 1 | Melta Gel |
| 347 | needs primitive: placed hazard (Hard Acrobatics Test to cross or 1d5 R Damage +1 per degree of failure) | 1 | Accordion Wire |
| 348 | needs primitive: poison (Difficult Toughness Test or 1d5 Strength and Toughness Damage, more per degree of failure) | 1 | Burnscour Rain |
| 349 | needs primitive: psychic nullification as a Reaction (Focus Power Test, -10 per degree on the enemy's test) | 1 | Astartes Psychic Hood |
| 350 | needs primitive: psychic power test penalty aura (2d10 m) and bonus to resist psychic powers | 1 | Null Rod |
| 351 | needs primitive: random reward table roll (Tables 13-3 to 13-6) | 1 | Gift of the Gods |
| 352 | needs primitive: ranged attacks against a stationary wearer count as Extreme Range (cameleoline) | 1 | Cameleoline Cloak |
| 353 | needs primitive: ranged attacks against a stationary wearer count one range bracket further, with 3 Armour Points on all locations, +10 Dodge and toxin Toughness Tests, +20 Concealment and Silent Move, and synskin invisibility | 1 | Vindicare Stealth Suit |
| 354 | needs primitive: re-roll of failed Tests against disease and toxins and Blood Loss stopped (drug), with a Toughness Test or 1d5 Damage ignoring Armour and Toughness Bonus | 1 | Rainbow |
| 355 | needs primitive: re-roll of failed Toughness Tests for half Toughness Bonus hours (drug) | 1 | Final Kiss |
| 356 | needs primitive: re-roll of the starting characteristic profile | 1 | Changing of the Ways |
| 357 | needs primitive: repeating blast (1d10 Energy, Blast (10), Unstable, pulsing every 1d10 Rounds until a 91+ on d100) with knockdown | 1 | Ork Pulsa-Mine |
| 358 | needs primitive: reward decided by gift and mutation counts (Daemon Prince, Chaos Spawn, or Chaos Armour and a Daemonic Weapon) | 1 | The Eye of God |
| 359 | needs primitive: rolled-radius area (6d10 m) Willpower test, Stunned one Round per degree of failure | 1 | Nightmare Choir |
| 360 | needs primitive: senses, climbing or non-combat movement (+30 Climb Tests on regular surfaces, +10 on scree) | 1 | Spider Pads |
| 361 | needs primitive: senses, climbing or non-combat movement (+30 Climb Tests, no fall on a failure) | 1 | Astartes Harness |
| 362 | needs primitive: senses, climbing or non-combat movement (grav chute descent, a badly failed landing deals 1d10 I to the legs) | 1 | Grav Chute |
| 363 | needs primitive: senses, climbing or non-combat movement (grav chute safe descent, a failed Test counts as a fall of 2 m per degree of failure) | 1 | Grav Chute |
| 364 | needs primitive: servitor Damage repair (1d5 as a Full Action) beside a Tech-Use bonus (+20) | 1 | Astartes Omni-Tool |
| 365 | needs primitive: sight through darkness, smoke and solid objects, and a Psyniscience Test bonus (+10) | 1 | Aetherscrye Goggles |
| 366 | needs primitive: skill, utility or out-of-combat benefit (+10 Charm Tests in religious oratory to an Imperial audience) | 1 | Mefonte’s Orthodoxy |
| 367 | needs primitive: skill, utility or out-of-combat benefit (+10 Charm Tests, +20 in an enclosed area, on a Routine Willpower Test) | 1 | Pheromone Generator |
| 368 | needs primitive: skill, utility or out-of-combat benefit (+10 Common Lore Tests on the Ecclesiarchy, Heretics, Mutants or the Adepta Sororitas) | 1 | Rule of Sororitas |
| 369 | needs primitive: skill, utility or out-of-combat benefit (+10 Literacy, Lore and Search Tests on close examination) | 1 | Ocular Catechizer |
| 370 | needs primitive: skill, utility or out-of-combat benefit (+10 Survival Tests) | 1 | Calixis Survival Kit |
| 371 | needs primitive: skill, utility or out-of-combat benefit (+10 Tech-Use Tests to restart generators; recharges 1d5 las shots) | 1 | Thermal Gloves |
| 372 | needs primitive: skill, utility or out-of-combat benefit (+10 Trade (Copyist) Tests) | 1 | Auto Quill |
| 373 | needs primitive: skill, utility or out-of-combat benefit (+10 Trade Tests) | 1 | Auto Quill |
| 374 | needs primitive: skill, utility or out-of-combat benefit (+20 Focus Power Tests requiring profane symbols, +10 to Tests made as part of a Ritual) | 1 | Ritual Kit |
| 375 | needs primitive: skill, utility or out-of-combat benefit (+20 Focus Power Tests requiring sacrifice or profane symbols, from a rendered corpse) | 1 | Rendering Apothecarium |
| 376 | needs primitive: skill, utility or out-of-combat benefit (+20 Interrogation or Charm Tests against a restrained subject) | 1 | Nerve Induction Tines |
| 377 | needs primitive: skill, utility or out-of-combat benefit (+20 Research Tests on Common Lore (Ecclesiarchy) and Scholastic Lore (Imperial Creed)) | 1 | Litanies of Faith |
| 378 | needs primitive: skill, utility or out-of-combat benefit (+20 Research Tests on Forbidden Lore (Cults, Heresy)) | 1 | Liber Heresius |
| 379 | needs primitive: skill, utility or out-of-combat benefit (+20 Security Tests to open locks) | 1 | Multikey |
| 380 | needs primitive: skill, utility or out-of-combat benefit (+20 Social Skill Tests, by the text's content) | 1 | Blasphemous Texts |
| 381 | needs primitive: skill, utility or out-of-combat benefit (+5 Navigation (Surface) Tests, +10 at Good Craftsmanship) | 1 | Cartograph |
| 382 | needs primitive: skill, utility or out-of-combat benefit (Charm test audience multiplied by ten) | 1 | Bend Mortal Minds |
| 383 | needs primitive: skill, utility or out-of-combat benefit (Good Craftsmanship +10 Navigation (Stellar or Warp) Tests, Best +20) | 1 | Navis Prima |
| 384 | needs primitive: skill, utility or out-of-combat benefit (Navigation (Warp) by a Forbidden Lore (Warp) Test) | 1 | Elseways Charts |
| 385 | needs primitive: skill, utility or out-of-combat benefit (Routine Tech-Use Test to find toxins in food) | 1 | Poi-Savant |
| 386 | needs primitive: skill, utility or out-of-combat benefit (counts as a Wolf Pelt: Intimidate, Fellowship with Space Marines, Follower Loyalty) | 1 | Great Wolf Pelt |
| 387 | needs primitive: skill, utility or out-of-combat benefit (daemon-summoning ritual tests) | 1 | Castirian Soul Cage |
| 388 | needs primitive: skill, utility or out-of-combat benefit (detects poisoning on a Perception or Routine Medicae Test) | 1 | Toxin Wands |
| 389 | needs primitive: skill, utility or out-of-combat benefit (heat penalties and heat Fatigue fended off at the GM's discretion) | 1 | Shade-Servitor |
| 390 | needs primitive: skill, utility or out-of-combat benefit (one-time +30 Security or Tech-Use Test against a lock or security system) | 1 | Intrusion Spirit |
| 391 | needs primitive: skill, utility or out-of-combat benefit (proximity alarm) | 1 | Screamers |
| 392 | needs primitive: skill, utility or out-of-combat benefit (scouting drone with holomaps, -30 to detect it) | 1 | Sky Eye |
| 393 | needs primitive: skill, utility or out-of-combat benefit (warp navigation tests) | 1 | Prognosticator |
| 394 | needs primitive: smoke cloud (Smoke) | 1 | Blind Grenade |
| 395 | needs primitive: summon on the bearer's death (Blue Horrors) | 1 | Ecstatic Duplication |
| 396 | needs primitive: thrown dust cloud (Smoke) with psychic test modifiers inside it | 1 | Glimmerstone |
| 397 | needs primitive: thrown-weapon miss scatter (Bomb and Incendiary Miss Locations table) | 1 | Incendiary |
| 398 | needs primitive: toxin (Difficult Toughness Test or 1d10 Strength Damage plus 1d10 per degree of failure, paralysed at 0 Strength) | 1 | Deadlock (Toxin) |
| 399 | needs primitive: toxin (Hard Toughness Test or 1d10 Strength Damage plus 1d10 per degree of failure) | 1 | Spinebark Sap |
| 400 | needs primitive: toxin (Hard Toughness Test or 3d10 wounds ignoring Armour and Toughness Bonus) | 1 | Silver Anathema |
| 401 | needs primitive: toxin and entangle on hit (Toxic, Snare) | 1 | Skem Net |
| 402 | needs primitive: toxin delivery (1 m spray, Weapon Skill Test, dodged but not parried; the poison is a separate item) | 1 | Tox-Mister |
| 403 | needs primitive: toxin on damage (Toughness Test at -5 per point of damage; failure stuns for 1 round and gives a level of Fatigue per degree of failure) | 1 | Dark Eldar Scissorhand |
| 404 | needs primitive: toxin on hit (Very Hard Toughness Test or 2d10 wounds ignoring Armour and Toughness Bonus) | 1 | Barbed Ring/Venom Nail |
| 405 | needs primitive: toxin on hit (loaded toxins) | 1 | Æthéme Blade |
| 406 | needs primitive: toxin with delayed sleep (1d10 minutes) | 1 | Sleep Dust |
| 407 | needs primitive: variable damage multiplier (Unstable) | 1 | Morgauth Burn Caster |
| 408 | needs primitive: weapon cannot parry (Unwieldy) (melee as a chain knife) | 1 | Narthecium |
| 409 | needs primitive: weapon destruction on parry (Power Field); a Terminator-armour glove whose damage cell carries a footnote mark (2d10 E) | 1 | Astartes Chainfist |
| 410 | needs primitive: weapon jam and breakage tests (re-roll) | 1 | Syckle Oil |
| 411 | needs primitive: weapon platform (mounted heavy weapon always braced, moves 6 m as a Half Action, 15 AP) | 1 | Eldar Grav-platform |
| 412 | source: Armour Points Varies (category row, no values) | 1 | Primitive Armour |
| 413 | source: Armour Points cell 8/10 without its location split in the recovered text | 1 | Astartes Power Armour |
| 414 | source: Gauss quality rule not in the recovered text | 1 | Gauss Cannon |
| 415 | source: Legion Power Armour abilities given in another section (Mantle of Hate is that armour with upgrades) | 1 | Mantle of Hate |
| 416 | source: Shock quality rule not in the recovered text | 1 | Toxic Shock Blaster |
| 417 | source: no combat rule in the text (delay agent postpones a drug or toxin by 1d5 hours) | 1 | Delay Agent (Toxin) |
| 418 | source: no combat rule in the text (downtime removal of Insanity and Corruption Points) | 1 | Pain Glove |
| 419 | source: no combat rule in the text (emergency kit contents: light, power cell, rations, vox, air bottle, anti-radiation tablets, hull sealant) | 1 | Shipboard Emergency Kit |
| 420 | source: no combat rule in the text (palm light for intricate tasks; the text that follows is the servo-limb entry) | 1 | Thief ’s Light |
| 421 | source: no combat rule in the text (power cell for settlements, the rest of the row is the Lathe Blade and Opus Machina entries) | 1 | Isotropic Fuel Rods |
| 422 | source: no combat rule in the text (restraints hold a captive; the text that follows is the screamer and stummer entries) | 1 | Restraints |
| 423 | source: no combat rule in the text (sandbags filled for protection or as a pillow, no cover value stated) | 1 | Sandbags |
| 424 | source: no combat rule in the text (surgery between fights; a successful graft grants a trait or talent the sheet records) | 1 | Transgenic Grafting |
| 425 | source: row holds only its table cells (combat servitor profile given in another chapter) | 1 | Servitor (Combat) |
| 426 | source: rule given in another chapter (Chaos Armour, Chapter XIV) | 1 | Chaos Armour |
| 427 | source: rule given in another chapter (Daemon Weapons, Chapter XIV) | 1 | Daemon Weapon |
| 428 | source: rule given in another chapter (Grapplehawk, p.375) | 1 | Grapplehawk |
<!-- end generated -->


The kernel parity tests (`tests/test_codex_recovered_warhammer.py`) fight each converted weapon (the control hobgoblin wields it at the fixture attack +5, Strength Bonus 3) each converted armour (worn by the control evoker) and each converted mutation (borne by the control hobgoblin with the fixture characteristics, all 41, and the least legal roll of each change) for up to three rounds, and require identical turns on the Python reference and the Rust kernel.
