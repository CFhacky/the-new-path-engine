# Recovered-text 40K Roleplay and WFRP rows

`scripts/importers/codex_recovered_warhammer.py` is a plug-in converter (see `scripts/importers/__init__.py`) for the rows of six Codex families whose text was missing from the Codex export and was later recovered from the owner's books into the private export (`"text_source": "recovered"`): wh40krp_weapon, wh40krp_armour, wh40krp_forcefield, wh40krp_gear, wfrp_gear and wfrp_mutation. Rows that already had text are left to the family converters; this module never claims them.

The recovered text is private. The converter reads the export at runtime (`$NEW_PATH_CODEX_EXPORT`, else `../private/codex-build/engine_data.json` beside the checkout) and commits nothing from it: a receipt carries the SHA-256 of a row's text, and the tests check that no run of recovered text is in the committed files. Without the export the converter claims nothing and its tests skip, saying why.

## What converts

No d100-to-d20 exchange rate is applied, because none is ratified. A row converts only where the source's own numbers fit an engine shape as they stand.

- **Weapons** become `profile` attacks for a wielder whose attack total and Strength Bonus the sheet supplies (the same contract as the D35E and 5e weapon converters). Damage is the source roll: the 40K dice and bonus, or WFRP 2e's 1d10 plus the Damage rating; melee adds the Strength Bonus and ranged does not, per both core rules. Maximum range is four times the listed Range in 40K Roleplay (all five core rulebooks) and the long range in WFRP 2e, in feet. Neither system multiplies damage on a critical, so the multiplier is 1. A 40K quality shown in the recovered table row or "Class:" line but missing from the row's special cell (an OCR split, for example Blast on a frag grenade) is applied.
- **Weapon qualities the engine now carries**: Penetration (the Pen cell) becomes the profile's `pen`, which lowers the target's Armour Points (never below 0); the 40K Primitive quality becomes `primitive` (Armour Points doubled unless the armour is Primitive too); 40K Tearing and WFRP 2e Impact become `drop_lowest: 1` (one extra damage die, the lowest dropped: "roll two dice and choose the highest" for a one-die weapon; Dark Heresy's wording on a multi-die Tearing weapon stays a gap); WFRP 2e Armour Piercing is `pen: 1` ("ignore 1 Armour Point", Old World Armoury). A 40K Heavy weapon fires braced: the rule is `full_round` (bracing is a Half Action and "once braced the firer cannot move", Dark Heresy core); unbraced fire at -30 is not offered.
- **Armour** becomes the card's `armour` record and `dr`. One Armour Points value on every location is `{"points": AP}`; partial coverage is a location map `{"points": {head, arms, body, legs}, "table": "40k" | "wfrp"}` with 0 on the locations the piece does not cover, and each hit rolls d100 on that system's hit location table (40K: Dark Heresy core Table 7-7; WFRP 2e: Old World Bestiary Table AP-1). The card's `dr` counts the body's points. 40K Primitive armour carries `"primitive": true` (half its points, rounded up, against non-Primitive weapons). Armour whose text adds another rule does not convert.
- **Mutations** convert when every sentence of the effect is a melee natural attack with a stated damage (SB plus or minus N, or a Damage N hit: 1d10+N) or the Natural Weapons talent, Armour Points on all locations, a rolled or fixed change to a main-profile characteristic (WS, BS, S, T, Ag, Int, WP, Fel), a repeat-gain rule for these, or plain description, and the mutation carries no Fear points. The attack is a `profile` like a weapon's (the bearer's attack total and Strength Bonus come from the sheet, `gains` scales a stated repeat-gain increase). The Natural Weapons talent makes the bearer "count as being armed with a hand weapon" (`vendor/wfrp2e-foundry/packs/talents.db:108`), whose damage is SB with no qualities (`weapons.db:18`); its parry and disarm clauses are listed as omitted. The Armour Points add to the bearer's `dr` (natural Armour Points stack with worn armour). Each characteristic change is an initial `{op: "mod", stat: "char.<k>"}` modifier (`abilities.CHARACTERISTICS`, see `tests/test_wfrp_characteristics.py`): the source rolls it once when the mutation is gained, so the sheet supplies the result in `rolls` and the converter checks it lies within the stated dice (times `gains` for a change that repeats on each gain). The bearer's card must carry `characteristics`; a Strength change moves the Strength Bonus of every `sb_damage` profile, a Toughness change the Toughness Bonus held in `dr`, and the other six move only d100 tests, which the engine has none of (listed as omitted). `apply_fragment` puts the result on a sheet. A Gift that grants a named mutation takes that mutation's result. Any other sentence names the row's gap: the secondary profile (A, W, M, Mag), a characteristic halved, averaged or set to a value, and a rolled table stay gaps. A mutation that would convert but for its Fear points is listed under that gap: the engine has no Fear or Terror test, and the Tome of Corruption's rule for turning Fear points into Fear or Terror is not in the export.
- **Force fields and gear** do not convert. Each gets the first rule the engine cannot express, found in its fields or text. Gear with no combat rule at all keeps the tag `no combat rule: inert item` here; when the row also has a description and that description names no combat term, `scripts/importers/inert_items.py` converts it into an inert item record that a sheet's `inventory` carries (see [carried items](CARRIED_ITEMS.md#inert-items-from-the-codex)); `inert_item` returns that record.
- **Hand translations.** Rows the patterns above do not read were translated by hand from each row's text, in rank order from the corpus-translator queue, and committed in `scripts/importers/data/codex_recovered_warhammer/rules.json` (rules, numbers and the SHA-256 of every export row of that name; no book text). An entry is a parsed mutation (a natural attack with its repeat-gain step, or rolled characteristic changes the sheet supplies), a parsed weapon (the Baleful Eye fires its named pistol's profile at a Range of 10 m), unconditional d100 test modifiers (drugs whose side effect outlasts any fight), or the row's verdict: the first missing primitive, a source fault, or a no-combat verdict that `scripts/importers/noncombat.py` reads. An entry applies only while every row's text still has a listed digest; otherwise the row reports `source: text changed since its hand translation`. A mutation with Fear points stays under that gap even when hand-read, as for the patterns.
- A 40K special cell that OCR ran into the weight column and the next table rows ends at the first piece with a digit; the entry's own table row is still checked for qualities.

The receipts list what a converted profile leaves to the engine: the d100 test, Righteous Fury (the engine's Fury applies), range-band modifiers, and 40K auto-fire modes, clip and reload.

## Counts and gaps

<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->
| Family | Recovered rows | Converted | Gap |
|---|---:|---:|---:|
| wfrp_gear | 104 | 54 | 50 |
| wfrp_mutation | 505 | 40 | 465 |
| wh40krp_armour | 140 | 112 | 28 |
| wh40krp_forcefield | 13 | 0 | 13 |
| wh40krp_gear | 587 | 16 | 571 |
| wh40krp_weapon | 585 | 161 | 424 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | no combat rule: inert item (name, weight, cost, availability) | 259 | Backpack; Charm; Chrono |
| 2 | needs primitive: d100 test modifier | 200 | Addiction; Addiction; Additional Eye |
| 3 | needs primitive: d100 Parry test modifier | 97 | Axe; Hammer; Improvised |
| 4 | needs primitive: Fear points toward Fear and Terror (mutation) | 86 | Beak; Beak; Beast with a Thousand… |
| 5 | needs primitive: d100 item damage effect | 55 | Explosive collar; Sacred Machine Oil; Slaught |
| 6 | needs primitive: WFRP talent grant | 54 | Bird’s Leg; Bird’s Leg; Blood Lust |
| 7 | needs primitive: WFRP secondary characteristic (A, W, M, Mag) | 45 | Animalistic Legs; Animalistic Legs; Animalistic Legs |
| 8 | needs primitive: d100 ranged utility (range bands) | 39 | Clothing; Glow-globe/Lamp pack; Lascutter |
| 9 | needs primitive: weapon jam | 37 | Bomb; Firearm; Hochland Long Rifle |
| 10 | needs primitive: weapon destruction on parry (Power Field) | 36 | Power Blade; Omnissian Axe (Sollex); Power Fist (Mezoa) |
| 11 | needs primitive: area weapon (Blast) | 31 | Frag; Fire Bomb; Multi-Melta (Mars) |
| 12 | needs primitive: Fear or Terror | 30 | Cowardice; Cowardice; Detachable Limbs |
| 13 | needs primitive: per-location armour points | 29 | Beweaponed Extremities; Beweaponed Extremities; Elastic Limbs |
| 14 | no combat rule: descriptive or roleplaying effect | 28 | Bizarre Coloration; Bizarre Coloration; Bizarre Coloration |
| 15 | needs primitive: range-dependent damage (Scatter) | 23 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| 16 | needs primitive: area weapon and burning (Flame) | 22 | Hand Flamer; Flamer; Hand Flamer (Mezoa) |
| 17 | needs primitive: armour side rule in its text | 20 | Hide Armour; Power Armour; Power Armour |
| 18 | needs converter: situational d100 test modifier or another rule in the text | 17 | Cameleoline Cloak; Stummers; Optical Mechadendrite |
| 19 | needs primitive: 40K Roleplay talent or trait grant | 17 | Ballistic Mechadendrite; Photo-visors/Photo-contacts; Augmented Senses |
| 20 | needs primitive: reload taking a Full Action or more | 17 | Crossbow; Crossbow Pistol; Staff Sling |
| 21 | needs primitive: automatic fire (degrees of success) | 16 | Heavy Stubber; Heavy Bolter; Krak |
| 22 | needs primitive: toxin on hit (Toxic) | 16 | Needle Pistol; Needle Rifle; Virus |
| 23 | needs primitive: unparryable attack (Flexible) | 14 | Flail; Electro-Flail; Groxwhip |
| 24 | needs primitive: percentile hit negation (Protection Rating) with overload roll | 13 | Astartes Combat Shield; Astartes Storm Shield; Iron Halo |
| 25 | needs primitive: stun on hit (Shocking) | 13 | Shock Maul; Officer s Cutlass; Shock Glove |
| 26 | needs primitive: critical value modifier (Precise) | 12 | Fangs; Fangs; Piercing Tongue |
| 27 | needs primitive: damage that ignores Armour Points | 12 | Acid Excretion; Acid Excretion; Breathe Fire |
| 28 | needs primitive: granted companion, steed, item or death effect | 11 | Multiplication; Multiplication; Chaos Hounds |
| 29 | needs primitive: stun on hit (Concussive) | 11 | Krak Grenade; Hunting Lance; Cruciform of the Crusade |
| 30 | needs primitive: Insanity, Corruption or Fear | 10 | Amasec; De-Tox; Frenzon |
| 31 | needs primitive: WFRP skill grant | 10 | Extra Mouth; Extra Mouth; Extra Mouth |
| 32 | needs primitive: hit locations | 10 | Enormous Head; Enormous Head; Limb Transference |
| 33 | needs primitive: toxin | 10 | Re-Breather; Rebreather; Shipboard Emergency Kit |
| 34 | needs primitive: weapon cannot parry (Unwieldy) | 10 | Great Weapon; Axe; Scythe |
| 35 | needs primitive: damage die cap (Primitive X) | 9 | Hand Bow; Bow; Sling |
| 36 | needs primitive: Fatigue levels | 8 | Sacred Unguents; Slaught; Dilation Field |
| 37 | needs primitive: d100 Parry and Dodge modifier (Fast) | 8 | Wood Elf Hunting Spear; Tilean Pike; Demilance (Cavalry Spear) |
| 38 | needs primitive: Insanity Points or Corruption | 7 | Madness; Madness; Madness |
| 39 | needs primitive: d100 Parry and Dodge modifier (Slow) | 7 | Military Pick; Khopesh; Claymore |
| 40 | needs primitive: Penetration doubled at Short Range (Melta) | 6 | Digi-melta; Inferno Pistol; Legion Meltagun |
| 41 | needs primitive: Wounds healing on the d100 sheet | 6 | Autosanguine; Black Blood; Feral Healer’s Kit |
| 42 | needs primitive: post-hit wound damage (Crippling) | 6 | Harpoon Gun; Axon Razor; Thresher Support Gun |
| 43 | needs primitive: random mutation table roll (grants another mutation) | 6 | Chaos Mutation; Chaos Mutation; Chaos Mutation |
| 44 | needs primitive: weapon side rule in its text | 6 | Hand Cannon; Hand Cannon; Hand Cannon |
| 45 | needs primitive: WFRP secondary characteristic (Movement) in two of the three rolled forms | 5 | Extra Joints; Extra Joints; Extra Joints |
| 46 | needs primitive: alternate fire mode (Maximal) | 5 | Plasma Pistol; Legion Plasma Gun; Legion Plasma Pistol |
| 47 | needs primitive: area weapon (Spray) | 5 | Flamer; Hand Flamer; Heavy Flamer |
| 48 | needs primitive: entangle on hit (Snare) | 5 | Bola; Lasso; Net |
| 49 | needs primitive: ignore Unnatural Toughness (Felling) | 5 | Long Las; Long-Las; Reaver Long Rifl e |
| 50 | needs primitive: stun on hit (Pummelling) | 5 | Mace/Hammer; Great Mace/Warhammer; Gauntlet/Knuckle-duster |
| 51 | needs primitive: two hits per success (Storm) | 5 | Storm Bolter (Mars); Astartes Storm Bolter; Ryza-pattern Storm Bolter |
| 52 | needs converter: implant effect depends on Craftsmanship grade | 4 | Cortex Implants; Cortex Implants; Synthetic Muscle Grafts |
| 53 | needs primitive: crewed war machine | 4 | Bellybow; Bolt Thrower; Oxybeles |
| 54 | needs primitive: degrees-of-success riders (Razor Sharp doubles Pen) | 4 | Eviscerator; Flensing Blade; Chain Glaive |
| 55 | needs primitive: two hits per success (Twin-Linked) | 4 | Reaper Autocannon; Combi-Bolter; Legion Combi- bolter |
| 56 | source: rule given in another chapter (Daemonic Names, Chapter XVIII p.239) | 4 | Daemonic Name; Daemonic Name; Daemonic Name |
| 57 | needs converter: gear characteristic or characteristic-test rule | 3 | Screamer; Screamer; Screamer |
| 58 | needs converter: weapon with both melee and thrown profiles | 3 | Spear; Knife; Spear of Countless Eyes |
| 59 | needs primitive: bonus damage against daemons (Sanctified) | 3 | Purgatus Crossbow; Hellax Infernus; Malleus Psycannon |
| 60 | needs primitive: d100 Parry test modifier (Defensive) | 3 | Sword; Quarterstaff; Shield |
| 61 | needs primitive: extra limb wielding an additional weapon (Prehensile Tail) | 3 | Prehensile Tail; Prehensile Tail; Prehensile Tail |
| 62 | needs primitive: fire every other round (Recharge) | 3 | Plasma Pistol; Plasma Gun; Foul Sceptre |
| 63 | needs primitive: lost limb effects (WFRP p.134), rolled location | 3 | Limb Loss; Limb Loss; Limb Loss |
| 64 | needs primitive: off-hand Parry (Balanced) | 3 | Buckler; Main Gauche; Sword-breaker |
| 65 | needs primitive: percentile hit negation (force field) | 3 | Sandbags; Immateria Ward; Crown of Prospero |
| 66 | needs primitive: psychic channelling (Force) | 3 | Force Staff; Staff of Change; Force Dagger |
| 67 | needs primitive: vehicle-mounted weapon | 3 | Astartes Chainfist; Hellstrike Missiles; Hunter-Killer Missile |
| 68 | source: rule given in another chapter (Daemonic Familiars, Chapter XVII) | 3 | Nurgling Familiar; Familiar; Familiar |
| 69 | needs converter: characteristic divided by a factor (S and T divided by four) | 2 | Puny; Puny |
| 70 | needs primitive: Impact only in the first round (Tiring) | 2 | White Wolf Hammer; Morning Star |
| 71 | needs primitive: WFRP critical value modifier | 2 | Long Neck; Long Neck |
| 72 | needs primitive: WFRP damage effect | 2 | Blood Substitution; Blood Substitution |
| 73 | needs primitive: WFRP initiative modifier | 2 | Eyestalks; Eyestalks |
| 74 | needs primitive: WFRP secondary characteristic (Movement) and loss of weapon use | 2 | Quadruped/Biped; Quadruped/Biped |
| 75 | needs primitive: bearer becomes a Chaos Spawn NPC; granted Chaos Spawn followers | 2 | Chaos Spawn; Chaos Spawn |
| 76 | needs primitive: drug granting a random psychic power (Spook) | 2 | Spook; Spook |
| 77 | needs primitive: extra damage on Righteous Fury (Volatile) | 2 | Astartes Plasma Gun (Ragefire); Astartes Plasma Pistol |
| 78 | needs primitive: machine disruption field (Haywire) | 2 | Static Repeater; Haywire Rifle |
| 79 | needs primitive: minimum damage die (Proven) | 2 | Hell Hammer Lascannon; Cavalry Spear |
| 80 | needs primitive: pull an unsecured metal object to hand at range (Willpower test, 20 m) | 2 | Ferric Lure Implants; Ferric Lure Implants |
| 81 | source: Armour Points 0 (utility item) | 2 | Great Wolf Pelt; Salamanders’ Mantle |
| 82 | source: Fear points cell not a single number | 2 | Shrink; Shrink |
| 83 | source: quality cell holds other columns (OCR) | 2 | Shotcannon; Ryza-pattern Plasma Gun |
| 84 | source: weapon rule given only in its text (Special) | 2 | Halberd; Repeater Crossbow |
| 85 | needs converter: mutation Armour Points on one location (Head) merged into the bearer's armour record | 1 | Face of a Juggernaut |
| 86 | needs converter: player-distributed characteristic points (1d10 total, at most half in one) | 1 | Might of Chaos |
| 87 | needs primitive: 40K Roleplay talent or trait grant (Heightened Senses, Dark Sight) | 1 | Advanced Helmet Systems |
| 88 | needs primitive: Blood Loss condition (Medicae test difficulty) | 1 | Cast Spray |
| 89 | needs primitive: Deathwatch Cohesion and Squad Mode | 1 | Blood of Heroes |
| 90 | needs primitive: Fear trait and Unnatural Weapon Skill trait (Skull Mask) | 1 | Skull Mask of Ang’grath |
| 91 | needs primitive: Regeneration trait (rule in the core rulebook) | 1 | Sweetmeats |
| 92 | needs primitive: Unnatural Ballistic Skill trait toggled as a Half Action | 1 | Ocular Sight |
| 93 | needs primitive: Unnatural Strength trait | 1 | Synthmuscle |
| 94 | needs primitive: Willpower test aura on melee opponents (no actions on failure, reactions kept, ends once passed) | 1 | Beguiling Gem |
| 95 | needs primitive: area weapon (Shrapnel) | 1 | Blunderbuss |
| 96 | needs primitive: armour doubled against fire, acids and corrosives | 1 | Volcanis Shroud |
| 97 | needs primitive: aura forcing a Willpower test that lowers Psy Rating per degree of failure | 1 | Talisman of Tzeentch |
| 98 | needs primitive: bonus damage against daemons (Holy) | 1 | Daemon Pike |
| 99 | needs primitive: d100 attack test penalty against the wearer (range-dependent) | 1 | Masking Screen |
| 100 | needs primitive: daemon weapon qualities (Aetheric Render, Heart Seeker) | 1 | Hesht |
| 101 | needs primitive: daemon weapon qualities (Null, Incandescent Blast) | 1 | Sceptre of a Thousand Moons |
| 102 | needs primitive: daemon weapon qualities (Void Chill, Dark Fire, Warp Touched, Light Eater) | 1 | Midnight |
| 103 | needs primitive: damage bonus only in the first round of melee, by wielder race (Orc Choppa) | 1 | Orc Choppa |
| 104 | needs primitive: damage that ignores Toughness Bonus (3 points) | 1 | Fire Lance |
| 105 | needs primitive: disease (Neiglish Rot) | 1 | Neiglish Rot |
| 106 | needs primitive: disease (rolled plague) | 1 | Plague |
| 107 | needs primitive: drug doses (self-injection as a Half Action) | 1 | Chem Injector |
| 108 | needs primitive: extra limb carrying a weapon (breacher) | 1 | Mining Helot Augmetics |
| 109 | needs primitive: granted Chaos Weapon with rolled properties (Chapter XIV) | 1 | Chaos Weapon |
| 110 | needs primitive: granted daemonic steed (Chapter XVIII) | 1 | Daemon Steed |
| 111 | needs primitive: granted steed (Chaos Steed, Table 13-2) | 1 | Chaos Steed |
| 112 | needs primitive: grants another Gift's effect (Sadist-Masochist) to whoever drinks, for 1d10 rounds | 1 | Curious Eruptions |
| 113 | needs primitive: ignore mundane armour (Warp Weapon) | 1 | Fang Dagger |
| 114 | needs primitive: living weapon (Living Weapon) | 1 | Snappa Gun |
| 115 | needs primitive: negates the Force quality of weapons used against the wearer | 1 | Obsidian Armour |
| 116 | needs primitive: opposed test removing psychic powers per degree of success | 1 | Vortex Pendant |
| 117 | needs primitive: random reward table roll (Tables 13-3 to 13-6) | 1 | Gift of the Gods |
| 118 | needs primitive: re-roll of the starting characteristic profile | 1 | Changing of the Ways |
| 119 | needs primitive: skill, utility or out-of-combat benefit (daemon-summoning ritual tests) | 1 | Castirian Soul Cage |
| 120 | needs primitive: skill, utility or out-of-combat benefit (proximity alarm) | 1 | Screamers |
| 121 | needs primitive: skill, utility or out-of-combat benefit (warp navigation tests) | 1 | Prognosticator |
| 122 | needs primitive: smoke cloud (Smoke) | 1 | Blind Grenade |
| 123 | needs primitive: summon on the bearer's death (Blue Horrors) | 1 | Ecstatic Duplication |
| 124 | needs primitive: thrown-weapon miss scatter (Bomb and Incendiary Miss Locations table) | 1 | Incendiary |
| 125 | needs primitive: toxin on hit (loaded toxins) | 1 | Æthéme Blade |
| 126 | needs primitive: toxin with delayed sleep (1d10 minutes) | 1 | Sleep Dust |
| 127 | needs primitive: variable damage multiplier (Unstable) | 1 | Morgauth Burn Caster |
| 128 | source: Armour Points Varies (category row, no values) | 1 | Primitive Armour |
| 129 | source: Armour Points cell 8/10 without its location split in the recovered text | 1 | Astartes Power Armour |
| 130 | source: Gauss quality rule not in the recovered text | 1 | Gauss Cannon |
| 131 | source: Legion Power Armour abilities given in another section (Mantle of Hate is that armour with upgrades) | 1 | Mantle of Hate |
| 132 | source: Shock quality rule not in the recovered text | 1 | Toxic Shock Blaster |
| 133 | source: rule given in another chapter (Daemon Weapons, Chapter XIV) | 1 | Daemon Weapon |
<!-- end generated -->


The kernel parity tests (`tests/test_codex_recovered_warhammer.py`) fight each converted weapon (the control hobgoblin wields it at the fixture attack +5, Strength Bonus 3) each converted armour (worn by the control evoker) and each converted mutation (borne by the control hobgoblin with the fixture characteristics, all 41, and the least legal roll of each change) for up to three rounds, and require identical turns on the Python reference and the Rust kernel.
