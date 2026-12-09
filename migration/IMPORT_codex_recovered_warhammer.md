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
- **Hand translations.** Rows the patterns above do not read were translated by hand from each row's text, in rank order from the corpus-translator queue, and committed in `scripts/importers/data/codex_recovered_warhammer/rules.json` (rules, numbers and the SHA-256 of every export row of that name; no book text). An entry is a parsed mutation (a natural attack with its repeat-gain step, or rolled characteristic changes the sheet supplies), a parsed weapon (the Baleful Eye fires its named pistol's profile at a Range of 10 m; the Exsanguinator strikes as the Astartes combat knife it counts as), unconditional d100 test modifiers (drugs whose side effect outlasts any fight; a medi-kit's Medicae bonus; an auspex's Awareness bonus), an armour record for armour whose prose states no fight rule beyond its table cells (the side-rule screen stops on words such as "only" or "bonus" in a description; the record is validated as the card's `armour`, and any non-fight rider, such as a Survival or Concealment bonus, is listed as omitted), or the row's verdict: the first missing primitive, a source fault, or a no-combat verdict that `scripts/importers/noncombat.py` reads. An entry applies only while every row's text still has a listed digest; otherwise the row reports `source: text changed since its hand translation`. A mutation with Fear points stays under that gap even when hand-read, as for the patterns.
- A 40K special cell that OCR ran into the weight column and the next table rows ends at the first piece with a digit; the entry's own table row is still checked for qualities.

The receipts list what a converted profile leaves to the engine: the d100 test, Righteous Fury (the engine's Fury applies), range-band modifiers, and 40K auto-fire modes, clip and reload.

## Counts and gaps

<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->
| Family | Recovered rows | Converted | Gap |
|---|---:|---:|---:|
| wfrp_gear | 104 | 54 | 50 |
| wfrp_mutation | 505 | 49 | 456 |
| wh40krp_armour | 140 | 119 | 21 |
| wh40krp_forcefield | 13 | 0 | 13 |
| wh40krp_gear | 587 | 22 | 565 |
| wh40krp_weapon | 585 | 161 | 424 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | no combat rule: inert item (name, weight, cost, availability) | 227 | Backpack; Charm; Chrono |
| 2 | needs primitive: Fear points toward Fear and Terror (mutation) | 149 | Additional Eye; Additional Eye; Beak |
| 3 | needs primitive: d100 Parry test modifier | 97 | Axe; Hammer; Improvised |
| 4 | needs primitive: d100 test modifier | 89 | Filtration Plugs; Infra-Red Goggles; Medikit |
| 5 | needs primitive: d100 item damage effect | 43 | Explosive collar; Sacred Machine Oil; Slaught |
| 6 | needs primitive: weapon jam | 38 | Bomb; Firearm; Hochland Long Rifle |
| 7 | needs primitive: weapon destruction on parry (Power Field) | 36 | Power Blade; Omnissian Axe (Sollex); Power Fist (Mezoa) |
| 8 | needs primitive: area weapon (Blast) | 31 | Frag; Fire Bomb; Multi-Melta (Mars) |
| 9 | needs primitive: d100 ranged utility (range bands) | 31 | Clothing; Glow-globe/Lamp pack; Lascutter |
| 10 | no combat rule: descriptive or roleplaying effect | 31 | Bizarre Coloration; Bizarre Coloration; Bizarre Coloration |
| 11 | needs primitive: WFRP secondary characteristic (A, W, M, Mag) | 30 | Animalistic Legs; Animalistic Legs; Animalistic Legs |
| 12 | needs primitive: range-dependent damage (Scatter) | 23 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| 13 | needs primitive: area weapon and burning (Flame) | 22 | Hand Flamer; Flamer; Hand Flamer (Mezoa) |
| 14 | needs primitive: Fear or Terror | 20 | Detachable Limbs; Detachable Limbs; Fear of Blood |
| 15 | needs primitive: reload taking a Full Action or more | 17 | Crossbow; Crossbow Pistol; Staff Sling |
| 16 | needs primitive: automatic fire (degrees of success) | 16 | Heavy Stubber; Heavy Bolter; Krak |
| 17 | needs primitive: toxin on hit (Toxic) | 16 | Needle Pistol; Needle Rifle; Virus |
| 18 | needs converter: situational d100 test modifier or another rule in the text | 14 | Stummers; Optical Mechadendrite; Utility Mechadendrite |
| 19 | needs primitive: unparryable attack (Flexible) | 14 | Flail; Electro-Flail; Groxwhip |
| 20 | needs primitive: per-location armour points | 13 | Inside Out; Inside Out; Iron-hard Skin |
| 21 | needs primitive: percentile hit negation (Protection Rating) with overload roll | 13 | Astartes Combat Shield; Astartes Storm Shield; Iron Halo |
| 22 | needs primitive: stun on hit (Shocking) | 13 | Shock Maul; Officer s Cutlass; Shock Glove |
| 23 | needs primitive: stun on hit (Concussive) | 11 | Krak Grenade; Hunting Lance; Cruciform of the Crusade |
| 24 | needs primitive: 40K Roleplay talent or trait grant | 10 | Photo-visors/Photo-contacts; Augmented Senses; Photo-Visors/Contacts |
| 25 | needs primitive: critical value modifier (Precise) | 10 | Fangs; Fangs; Piercing Tongue |
| 26 | needs primitive: damage that ignores Armour Points | 10 | Acid Excretion; Acid Excretion; Breathe Fire |
| 27 | needs primitive: toxin | 10 | Re-Breather; Rebreather; Shipboard Emergency Kit |
| 28 | needs primitive: weapon cannot parry (Unwieldy) | 10 | Great Weapon; Axe; Scythe |
| 29 | needs converter: implant effect depends on Craftsmanship grade | 9 | Bionic Arm; Cortex Implants; Cortex Implants |
| 30 | needs primitive: damage die cap (Primitive X) | 9 | Hand Bow; Bow; Sling |
| 31 | needs primitive: Fatigue levels | 8 | Sacred Unguents; Slaught; Dilation Field |
| 32 | needs primitive: Insanity, Corruption or Fear | 8 | De-Tox; Frenzon; De-tox |
| 33 | needs primitive: WFRP talent grant | 8 | Bird’s Leg; Bird’s Leg; Blood Lust |
| 34 | needs primitive: d100 Parry and Dodge modifier (Fast) | 8 | Wood Elf Hunting Spear; Tilean Pike; Demilance (Cavalry Spear) |
| 35 | needs primitive: hit locations | 8 | Enormous Head; Enormous Head; Limb Transference |
| 36 | needs primitive: d100 Parry and Dodge modifier (Slow) | 7 | Military Pick; Khopesh; Claymore |
| 37 | needs primitive: skill, utility or out-of-combat benefit (Acute Hearing Talent: hearing Perception Tests) | 7 | Extra Ear; Extra Ear; Extra Ear |
| 38 | source: Fear points cell not a single number | 7 | Extra Nose; Extra Nose; Extra Nose |
| 39 | needs primitive: Penetration doubled at Short Range (Melta) | 6 | Digi-melta; Inferno Pistol; Legion Meltagun |
| 40 | needs primitive: post-hit wound damage (Crippling) | 6 | Harpoon Gun; Axon Razor; Thresher Support Gun |
| 41 | needs primitive: random mutation table roll (grants another mutation) | 6 | Chaos Mutation; Chaos Mutation; Chaos Mutation |
| 42 | needs primitive: weapon side rule in its text | 6 | Hand Cannon; Hand Cannon; Hand Cannon |
| 43 | needs primitive: Insanity Points or Corruption | 5 | Madness; Madness; Madness |
| 44 | needs primitive: WFRP secondary characteristic (Movement) in two of the three rolled forms | 5 | Extra Joints; Extra Joints; Extra Joints |
| 45 | needs primitive: alternate fire mode (Maximal) | 5 | Plasma Pistol; Legion Plasma Gun; Legion Plasma Pistol |
| 46 | needs primitive: area weapon (Spray) | 5 | Flamer; Hand Flamer; Heavy Flamer |
| 47 | needs primitive: character replaced by a new one (Starting Careers roll, new Skills and Talents, 2d10 x 100 XP) and 1d10/2 Insanity Points | 5 | Soul Destruction; Soul Destruction; Soul Destruction |
| 48 | needs primitive: d100 test modifier against one source (Toughness Tests against airborne toxins and gas weapons, +20) | 5 | Bionic Respiratory System; Bionic Respiratory System; Bionic Respiratory System |
| 49 | needs primitive: entangle on hit (Snare) | 5 | Bola; Lasso; Net |
| 50 | needs primitive: ignore Unnatural Toughness (Felling) | 5 | Long Las; Long-Las; Reaver Long Rifl e |
| 51 | needs primitive: stun on hit (Pummelling) | 5 | Mace/Hammer; Great Mace/Warhammer; Gauntlet/Knuckle-duster |
| 52 | needs primitive: two hits per success (Storm) | 5 | Storm Bolter (Mars); Astartes Storm Bolter; Ryza-pattern Storm Bolter |
| 53 | needs primitive: WFRP Flier or Hoverer movement (rolled wing size) | 4 | Wings; Wings; Wings |
| 54 | needs primitive: Wounds healing on the d100 sheet | 4 | Feral Healer’s Kit; Feudal Healer’s Kit; Polygum |
| 55 | needs primitive: crewed war machine | 4 | Bellybow; Bolt Thrower; Oxybeles |
| 56 | needs primitive: degrees-of-success riders (Razor Sharp doubles Pen) | 4 | Eviscerator; Flensing Blade; Chain Glaive |
| 57 | needs primitive: profile averaged with a Fleshhound's (Chapter XVIII) and a granted Gift (Face of a Fleshhound) | 4 | Cross-Breed; Cross-breed; Cross-Breed |
| 58 | needs primitive: two hits per success (Twin-Linked) | 4 | Reaper Autocannon; Combi-Bolter; Legion Combi- bolter |
| 59 | source: rule given in another chapter (Daemonic Names, Chapter XVIII p.239) | 4 | Daemonic Name; Daemonic Name; Daemonic Name |
| 60 | needs converter: gear characteristic or characteristic-test rule | 3 | Screamer; Screamer; Screamer |
| 61 | needs converter: weapon with both melee and thrown profiles | 3 | Spear; Knife; Spear of Countless Eyes |
| 62 | needs primitive: WFRP talent grant (Frenzy) and hybrid-form profile changes while frenzied | 3 | Were; Were; Were |
| 63 | needs primitive: bonus damage against daemons (Sanctified) | 3 | Purgatus Crossbow; Hellax Infernus; Malleus Psycannon |
| 64 | needs primitive: d100 Parry test modifier (Defensive) | 3 | Sword; Quarterstaff; Shield |
| 65 | needs primitive: extra limb wielding an additional weapon (Prehensile Tail) | 3 | Prehensile Tail; Prehensile Tail; Prehensile Tail |
| 66 | needs primitive: fire every other round (Recharge) | 3 | Plasma Pistol; Plasma Gun; Foul Sceptre |
| 67 | needs primitive: gaze that holds the target without actions while maintained (Will Power Test each round) | 3 | Hypnotic Gaze; Hypnotic Gaze; Hypnotic Gaze |
| 68 | needs primitive: grants another mutation (Regeneration) | 3 | Regeneration; Regeneration; Regeneration |
| 69 | needs primitive: hallucinogen grenade effects on the user in combat (given by another row) | 3 | Obscura; Obscura; Obscura |
| 70 | needs primitive: lost limb effects (WFRP p.134), rolled location | 3 | Limb Loss; Limb Loss; Limb Loss |
| 71 | needs primitive: obeys spoken commands of any spellcaster (Intelligence falls to 0) | 3 | Mindless; Mindless; Mindless |
| 72 | needs primitive: off-hand Parry (Balanced) | 3 | Buckler; Main Gauche; Sword-breaker |
| 73 | needs primitive: one-handed firing penalty for Basic weapons (-20), which the glove removes | 3 | Recoil Gloves; Recoil Gloves; Recoil Glove |
| 74 | needs primitive: percentile hit negation (force field) | 3 | Sandbags; Immateria Ward; Crown of Prospero |
| 75 | needs primitive: psychic channelling (Force) | 3 | Force Staff; Staff of Change; Force Dagger |
| 76 | needs primitive: rolled sense loss with automatic test failures (Sensory Loss table) | 3 | Sensory Loss; Sensory Loss; Sensory Loss |
| 77 | needs primitive: skill, utility or out-of-combat benefit (-10% fine manipulation Tests) | 3 | Tentacle Fingers; Tentacle Fingers; Tentacle Fingers |
| 78 | needs primitive: vehicle-mounted weapon | 3 | Astartes Chainfist; Hellstrike Missiles; Hunter-Killer Missile |
| 79 | source: rule given in another chapter (Daemonic Familiars, Chapter XVII) | 3 | Nurgling Familiar; Familiar; Familiar |
| 80 | needs converter: characteristic chosen by the player (Weapon Skill or Ballistic Skill +1d10% per gain) | 2 | Weapon Master; Weapon Master |
| 81 | needs converter: characteristic divided by a factor (S and T divided by four) | 2 | Puny; Puny |
| 82 | needs converter: implant Armour Points on one location (Body) added to worn armour, and the Sprint Talent | 2 | Bionic Heart; Bionic Heart |
| 83 | needs converter: implant Armour Points on one location (Head) added to worn armour | 2 | Cranial Armour; Cranial Armour |
| 84 | needs primitive: Fear or Terror (Frightening Talent) | 2 | Face of a Keeper of Secrets; Face of a Lord of Change |
| 85 | needs primitive: Fear or Terror Tests replaced by a random 1d10 x 2-yard move | 2 | Trance; Trance |
| 86 | needs primitive: Impact only in the first round (Tiring) | 2 | White Wolf Hammer; Morning Star |
| 87 | needs primitive: Stinking Drunk condition, always on (WFRP core p.115) | 2 | Addiction; Addiction |
| 88 | needs primitive: WFRP critical value modifier | 2 | Long Neck; Long Neck |
| 89 | needs primitive: WFRP damage effect | 2 | Blood Substitution; Blood Substitution |
| 90 | needs primitive: WFRP initiative modifier | 2 | Eyestalks; Eyestalks |
| 91 | needs primitive: WFRP secondary characteristic (Magic +1) | 2 | Malign Sorcerer; Malign Sorcerer |
| 92 | needs primitive: WFRP secondary characteristic (Movement) and loss of weapon use | 2 | Quadruped/Biped; Quadruped/Biped |
| 93 | needs primitive: WFRP secondary characteristic (Wounds +2 per gain) | 2 | Chaos Organ; Chaos Organ |
| 94 | needs primitive: WFRP talent grant (Frenzy on a failed Will Power Test on meeting anyone) | 2 | Manic Fighter; Manic Fighter |
| 95 | needs primitive: WFRP talent grant (Frenzy on meeting a rolled hated subject) | 2 | Irrational Hatred; Irrational Hatred |
| 96 | needs primitive: WFRP talent grant (Frenzy) | 2 | Frenzy; Frenzy |
| 97 | needs primitive: Will Power Test before each melee attack (Cowardice) | 2 | Cowardice; Cowardice |
| 98 | needs primitive: armour restriction (no helmet except Chaos Armour) | 2 | Mane of Hair; Mane of Hair |
| 99 | needs primitive: attack only against stationary targets | 2 | Lascutter; Lascutter |
| 100 | needs primitive: banishment on a failed Will Power Test (a round wounded in melee without wounding back) | 2 | Dimensional Instability; Dimensional Instability |
| 101 | needs primitive: bearer becomes a Chaos Spawn NPC; granted Chaos Spawn followers | 2 | Chaos Spawn; Chaos Spawn |
| 102 | needs primitive: d100 Weapon Skill and Ballistic Skill Test penalty (-20%) for 1d10/5 weeks, and two-handed weapons only when seated | 2 | Upside-down; Upside-down |
| 103 | needs primitive: d100 bonus on Will Power Tests against magic (+20%) | 2 | Magic Resistant; Magic Resistant |
| 104 | needs primitive: d100 penalty on opponents' melee Weapon Skill Tests (-10%) | 2 | Cloud of Flies; Cloud of Flies |
| 105 | needs primitive: d100 penalty on the Weapon Skill Tests of everyone within 2 yards (-5%) | 2 | Foul Stench; Foul Stench |
| 106 | needs primitive: disease (The Galloping Trots, spread through touched food) | 2 | Foetid Touch; Foetid Touch |
| 107 | needs primitive: divination or information (telepathic message and surface-thought reading by Will Power Tests, with Insanity Points) | 2 | Telepathy; Telepathy |
| 108 | needs primitive: drug granting a random psychic power (Spook) | 2 | Spook; Spook |
| 109 | needs primitive: duplicate character splitting off half the Wounds | 2 | Duplication; Duplication |
| 110 | needs primitive: extra damage on Righteous Fury (Volatile) | 2 | Astartes Plasma Gun (Ragefire); Astartes Plasma Pistol |
| 111 | needs primitive: extra ranged attack as a Free Action (linked weapon) | 2 | MIU Weapon Interface; MIU Weapon Interface |
| 112 | needs primitive: extra ranged attack as a Reaction (mechadendrite Compact pistol) | 2 | Ballistic Mechadendrite; Ballistic Mechadendrite |
| 113 | needs primitive: extra ranged attack as a Reaction (mechadendrite laspistol, Compact) | 2 | Ballistic Mechadendrite; Ballistic Mechadendrite |
| 114 | needs primitive: granted companion, steed, item or death effect | 2 | Chaos Hounds; Collar of Khorne |
| 115 | needs primitive: grants another mutation (random roll) | 2 | Mark of Nurgle; Mark of Slaanesh |
| 116 | needs primitive: immunity to spells of named WFRP lores (Petty, Lesser, Arcane Lore) | 2 | Magic Immune; Magic Immune |
| 117 | needs primitive: lost action on a failed Toughness Test for a melee attacker who hits the bearer (breathing creatures only) | 2 | Spores; Spores |
| 118 | needs primitive: machine disruption field (Haywire) | 2 | Static Repeater; Haywire Rifle |
| 119 | needs primitive: minimum damage die (Proven) | 2 | Hell Hammer Lascannon; Cavalry Spear |
| 120 | needs primitive: pull an unsecured metal object to hand at range (Willpower test, 20 m) | 2 | Ferric Lure Implants; Ferric Lure Implants |
| 121 | needs primitive: ranged attacks against a stationary wearer count one range bracket further (cameleoline) | 2 | Cameleoline Combat Armour; Cameleoline Cloak |
| 122 | needs primitive: rolled gas cloud (small template, drifting, 1d10/2 rounds) released when attacked or testing Fear | 2 | Uncontrollable Flatulence; Uncontrollable Flatulence |
| 123 | needs primitive: rolled melee reach extension (1d10 x 2 yards per round, hits only the arms) | 2 | Elastic Limbs; Elastic Limbs |
| 124 | needs primitive: senses, climbing or non-combat movement (leap distance from Movement and Strength Bonus) | 2 | Powerful Legs; Powerful Legs |
| 125 | needs primitive: skill, utility or out-of-combat benefit (+10% scent Perception Tests, Follow Trails Skill) | 2 | Long Nose; Long Nose |
| 126 | needs primitive: skill, utility or out-of-combat benefit (Follow Trail Skill) | 2 | Snout; Snout |
| 127 | needs primitive: telekinetic object handling (Will Power Test each round, 10 yards, at half WS, BS, S and Ag) | 2 | Telekinesis; Telekinesis |
| 128 | needs primitive: teleport in line of sight (24 yards, Will Power Test, Full Action) with mishap scatter | 2 | Teleport; Teleport |
| 129 | needs primitive: vanishing from the fight on a rolled 10 (1d10 rounds), rolled Controllable or Uncontrollable form | 2 | Temporal Instability; Temporal Instability |
| 130 | source: quality cell holds other columns (OCR) | 2 | Shotcannon; Ryza-pattern Plasma Gun |
| 131 | source: weapon rule given only in its text (Special) | 2 | Halberd; Repeater Crossbow |
| 132 | needs converter: bundle of other items' benefits (preysense goggles, rebreather, photo-visor, vox-caster, micro-bead) by Craftsmanship | 1 | Helmet Augmentations |
| 133 | needs converter: cloak Armour Points on one location (Body, Primitive) added to worn armour | 1 | Braid Cloak |
| 134 | needs converter: implant Armour Points on locations (Arms, Body, Legs) added to worn armour | 1 | Subskin Armour |
| 135 | needs converter: mutation Armour Points on one location (Head) merged into the bearer's armour record | 1 | Face of a Juggernaut |
| 136 | needs converter: mutation states two attacks (Natural Weapons bite and a 12-yard fire ball of three Damage 3 hits) | 1 | Flaming Arm |
| 137 | needs converter: per-mission choice of Digital Flamer, Laser or Melta (Deathwatch core p.153) fitted to a bionic arm | 1 | Digital Housing |
| 138 | needs converter: player-distributed characteristic points (1d10 total, at most half in one) | 1 | Might of Chaos |
| 139 | needs converter: weapon damage type not stated (1d5+2 plus SB, Pen 2) and Craftsmanship variants | 1 | Blade-tines |
| 140 | needs primitive: 40K Roleplay talent or trait grant (Dark Sight), immunity to photon flash, re-roll of failed Perception Tests | 1 | Vindicare Spy Mask |
| 141 | needs primitive: 40K Roleplay talent or trait grant (Heightened Senses, Dark Sight) | 1 | Advanced Helmet Systems |
| 142 | needs primitive: Armour Penetration reduction on incoming attacks (counts as an Adamantine Mantle) and immunity to catching fire | 1 | Salamanders’ Mantle |
| 143 | needs primitive: Armour Points against one damage source (6 AP on the Legs versus corrosives) | 1 | Slither Boots |
| 144 | needs primitive: Bewilder condition on a failed Toughness Test after a lick attack (1d10 hours) | 1 | Face of a Fiend |
| 145 | needs primitive: Blood Loss condition (Medicae test difficulty) | 1 | Cast Spray |
| 146 | needs primitive: Deathwatch Cohesion and Squad Mode | 1 | Blood of Heroes |
| 147 | needs primitive: Deathwatch Cohesion and Squad Mode (+5 Ballistic Skill Tests in Squad Mode) | 1 | Astartes Signum |
| 148 | needs primitive: Fear trait (Fear Rating 1, cumulative with other sources) | 1 | Death Mask |
| 149 | needs primitive: Fear trait and Unnatural Weapon Skill trait (Skull Mask) | 1 | Skull Mask of Ang’grath |
| 150 | needs primitive: Focus Power and Ritual test difficulty aura (20 m) and Psychic Phenomena roll modifier | 1 | Q’Sal Crystal Spire |
| 151 | needs primitive: Preysense sight (vision mode) beside the helmet's Head Armour Points | 1 | Diagnostor Helmet |
| 152 | needs primitive: Psy Rating increase (+2 for 1d5+1 minutes) and Psychic Phenomena roll modifier | 1 | Geist |
| 153 | needs primitive: Regeneration trait (rule in the core rulebook) | 1 | Sweetmeats |
| 154 | needs primitive: Shocking effect on a melee attacker who hits the wearer with a conductive weapon | 1 | Shock Carapace |
| 155 | needs primitive: Toughness Bonus +1 on the Body location and the Sprint Talent (Exceptional craftsmanship) | 1 | Bionic Heart |
| 156 | needs primitive: Unnatural Ballistic Skill trait toggled as a Half Action | 1 | Ocular Sight |
| 157 | needs primitive: Unnatural Strength trait | 1 | Synthmuscle |
| 158 | needs primitive: WFRP Flier or Hoverer movement (Hoverer Trait) | 1 | Walk as the Wind |
| 159 | needs primitive: WFRP secondary characteristic (Magic +1 per gain) | 1 | Gift of Magic |
| 160 | needs primitive: WFRP talent grant (Frenzy) and forced Frenzy on adjacent creatures (1d10 rounds) | 1 | Musk of Hate |
| 161 | needs primitive: Will Power Test for melee opponents or -10% on their Weapon Skill Tests against the bearer | 1 | Withering Gaze |
| 162 | needs primitive: Willpower test aura on melee opponents (no actions on failure, reactions kept, ends once passed) | 1 | Beguiling Gem |
| 163 | needs primitive: Willpower test whose degrees grant melee Damage re-roll, Zealous Hatred and Penetration to self and allies | 1 | Talisman of Burning Blood |
| 164 | needs primitive: Wounds healing on the d100 sheet (2 Damage a day, always Lightly Damaged) | 1 | Autosanguine |
| 165 | needs primitive: Wounds healing on the d100 sheet (2 Damage a day, always Lightly Wounded) | 1 | Black Blood |
| 166 | needs primitive: ammunition modifying the loaded weapon's profile (half range, Pen +2, Tearing, knock-down test) | 1 | Hyper-Density Penetrators |
| 167 | needs primitive: area burst (4 m radius) of Energy Damage reduced by Willpower Bonus instead of TB and Armour | 1 | Bloodskull Pendant |
| 168 | needs primitive: area that bars missile weapons (sandstorm, 100-yard diameter, -20% Perception Tests inside) | 1 | Call Sandstorm |
| 169 | needs primitive: area weapon (Shrapnel) | 1 | Blunderbuss |
| 170 | needs primitive: armour Agility penalty (-10), immunity to Flame weapons and AP 10 against Energy weapons | 1 | Augmetic Engine-Plate |
| 171 | needs primitive: armour Strength bonus (+20) and size increase by one step | 1 | Power Armour |
| 172 | needs primitive: armour Strength bonus (+20, light power armour +10) and size increase by one step | 1 | Power Armour |
| 173 | needs primitive: armour doubled against fire, acids and corrosives | 1 | Volcanis Shroud |
| 174 | needs primitive: armour side rule in its text | 1 | Hide Armour |
| 175 | needs primitive: armour that counts against psychic force, warp energy and Warp Weapon attacks | 1 | Sanctif ed Chain Coat |
| 176 | needs primitive: aura (WP Bonus x10 m) halving sonic Damage, with a Willpower test each turn against -10 to all Tests | 1 | Icon of Silence |
| 177 | needs primitive: aura forcing a Willpower test that lowers Psy Rating per degree of failure | 1 | Talisman of Tzeentch |
| 178 | needs primitive: banner aura for allies dedicated to Slaanesh (re-roll failed Willpower Tests, Damage taken -1) | 1 | Rapturous Standard |
| 179 | needs primitive: bonus damage against daemons (Holy) | 1 | Daemon Pike |
| 180 | needs primitive: compelled approach and hold (Will Power Test, 8 yards, +2 yards per gain) | 1 | Musk |
| 181 | needs primitive: d100 Parry test modifier (Unbalanced) (melee 1d10+2 I or R, Primitive) | 1 | Axe-Rake |
| 182 | needs primitive: d100 Parry test modifier (counts as a Staff: Balanced) | 1 | Dialogous Staff |
| 183 | needs primitive: d100 Parry test modifier (counts as an Axe: Unbalanced) | 1 | Sarissa |
| 184 | needs primitive: d100 attack test penalty against a stationary wearer (-30 Ballistic Skill) | 1 | Cameleoline Cloak |
| 185 | needs primitive: d100 attack test penalty against the wearer (range-dependent) | 1 | Masking Screen |
| 186 | needs primitive: d100 attack test penalty against the wearer while it moves (-30) | 1 | Holo-Armour |
| 187 | needs primitive: d100 penalty on opponents' melee Weapon Skill Tests (-10% per gain) and no natural healing | 1 | Hide of Nurgle |
| 188 | needs primitive: d100 test bonus against catching fire (+10), and the text sets aside the Primitive armour rule | 1 | Scale Armour |
| 189 | needs primitive: d100 test bonus against the Concussive quality (+10) | 1 | Talax Hide Armour |
| 190 | needs primitive: d100 test bonus against toxins and diseases (+20) and olfactory Fear Tests (+10) | 1 | Hospitaller Carapace |
| 191 | needs primitive: d100 test bonus triggered by dealing or taking a Wound (+10% S, T, WP for 1d10 rounds) | 1 | Sadomasochist |
| 192 | needs primitive: d100 test modifier against one source (Toughness Tests against sonic and Concussive effects) | 1 | Deadspace Earpiece |
| 193 | needs primitive: daemon weapon qualities (Aetheric Render, Heart Seeker) | 1 | Hesht |
| 194 | needs primitive: daemon weapon qualities (Null, Incandescent Blast) | 1 | Sceptre of a Thousand Moons |
| 195 | needs primitive: daemon weapon qualities (Void Chill, Dark Fire, Warp Touched, Light Eater) | 1 | Midnight |
| 196 | needs primitive: damage bonus only in the first round of melee, by wielder race (Orc Choppa) | 1 | Orc Choppa |
| 197 | needs primitive: damage die cap (Primitive X) (fires as a single-shot crossbow) | 1 | Grapnel & Line |
| 198 | needs primitive: damage that ignores Toughness Bonus (3 points) | 1 | Fire Lance |
| 199 | needs primitive: disease (Neiglish Rot) | 1 | Neiglish Rot |
| 200 | needs primitive: disease (Neiglish Rot, from stepping in the slime trail) | 1 | Trail of Slime |
| 201 | needs primitive: disease (rolled plague) | 1 | Plague |
| 202 | needs primitive: drug doses (self-injection as a Half Action) | 1 | Chem Injector |
| 203 | needs primitive: drug granting Unnatural Perception, Strength and Toughness (x2) for 1d5 rounds, with permanent characteristic loss | 1 | Barrage |
| 204 | needs primitive: drug granting Unnatural Strength and Toughness (5) for TB rounds, then characteristic Damage and Stunned | 1 | Barrage |
| 205 | needs primitive: drug granting talents and Unnatural Agility and Willpower (1) for TB rounds, then Toughness Damage | 1 | Barkweed Juice |
| 206 | needs primitive: dust form (Ethereal and Hoverer Traits, once per day) | 1 | Dust to Dust |
| 207 | needs primitive: ends ongoing drug, toxin and gas effects (the dose also Stuns for 1d10 minus Toughness Bonus Rounds) | 1 | De-Tox |
| 208 | needs primitive: ends ongoing drug, toxin and gas effects, then immunity to them for 1d10 Rounds | 1 | De-Tox |
| 209 | needs primitive: extra limb attack as a Reaction (2d10+14 I, Pen 10, Strength 75 with Unnatural Strength x2) | 1 | Astartes Servo-Arm |
| 210 | needs primitive: extra limb carrying a weapon (breacher) | 1 | Mining Helot Augmetics |
| 211 | needs primitive: firing into melee without penalty or hits on loaded allies | 1 | Spoor Targeter |
| 212 | needs primitive: full Wounds, Fatigue and Critical Damage restoration as a Full Action for a Fate Point | 1 | Blood Chalice |
| 213 | needs primitive: granted Chaos Weapon with rolled properties (Chapter XIV) | 1 | Chaos Weapon |
| 214 | needs primitive: granted companions (1d10 Nurglings per gain join melee; profile in Chapter XVIII) | 1 | Nurgling Infestation |
| 215 | needs primitive: granted daemonic steed (Chapter XVIII) | 1 | Daemon Steed |
| 216 | needs primitive: granted magic item holding a GM-chosen spell (Casting Roll of three dice) | 1 | Magic of Tzeentch |
| 217 | needs primitive: granted steed (Chaos Steed, Table 13-2) | 1 | Chaos Steed |
| 218 | needs primitive: grants 1d10/2 further mutations (random roll) | 1 | Mark of Tzeentch |
| 219 | needs primitive: grants another Gift's effect (Sadist-Masochist) to whoever drinks, for 1d10 rounds | 1 | Curious Eruptions |
| 220 | needs primitive: grants another mutation (Poisonous Bite) | 1 | Face of a Fleshhound |
| 221 | needs primitive: grants another mutation (Poisonous Bite) and the Unsettling Talent | 1 | Face of a Bloodletter |
| 222 | needs primitive: grants another mutation and a suit of Chaos Armour (Chapter XIV) | 1 | Mark of Khorne |
| 223 | needs primitive: grapple on a ranged hit, with a Strength-Test drag (6 yards) | 1 | Ensnaring Tongue |
| 224 | needs primitive: ignore mundane armour (Warp Weapon) | 1 | Fang Dagger |
| 225 | needs primitive: immunity to Disarm and extra Initiative Test dice per further gain | 1 | Weapon Hand |
| 226 | needs primitive: improvised explosive (1d10 E per kg, Blast radius by kilograms, catch fire) | 1 | Promethium |
| 227 | needs primitive: living weapon (Living Weapon) | 1 | Snappa Gun |
| 228 | needs primitive: negates the Force quality of weapons used against the wearer | 1 | Obsidian Armour |
| 229 | needs primitive: opposed test removing psychic powers per degree of success | 1 | Vortex Pendant |
| 230 | needs primitive: paralysis on a failed Toughness Test after a natural-weapon hit (1d10 rounds), Unsettling Talent | 1 | Face of a Beast |
| 231 | needs primitive: placed demolition charge (melta bomb Damage over about a minute) | 1 | Melta Gel |
| 232 | needs primitive: placed hazard (Hard Acrobatics Test to cross or 1d5 R Damage +1 per degree of failure) | 1 | Accordion Wire |
| 233 | needs primitive: poison (Difficult Toughness Test or 1d5 Strength and Toughness Damage, more per degree of failure) | 1 | Burnscour Rain |
| 234 | needs primitive: psychic nullification as a Reaction (Focus Power Test, -10 per degree on the enemy's test) | 1 | Astartes Psychic Hood |
| 235 | needs primitive: psychic power test penalty aura (2d10 m) and bonus to resist psychic powers | 1 | Null Rod |
| 236 | needs primitive: random reward table roll (Tables 13-3 to 13-6) | 1 | Gift of the Gods |
| 237 | needs primitive: ranged attacks against a stationary wearer count as Extreme Range (cameleoline) | 1 | Cameleoline Cloak |
| 238 | needs primitive: re-roll of the starting characteristic profile | 1 | Changing of the Ways |
| 239 | needs primitive: reward decided by gift and mutation counts (Daemon Prince, Chaos Spawn, or Chaos Armour and a Daemonic Weapon) | 1 | The Eye of God |
| 240 | needs primitive: rolled-radius area (6d10 m) Willpower test, Stunned one Round per degree of failure | 1 | Nightmare Choir |
| 241 | needs primitive: senses, climbing or non-combat movement (+30 Climb Tests, no fall on a failure) | 1 | Astartes Harness |
| 242 | needs primitive: servitor Damage repair (1d5 as a Full Action) beside a Tech-Use bonus (+20) | 1 | Astartes Omni-Tool |
| 243 | needs primitive: sight through darkness, smoke and solid objects, and a Psyniscience Test bonus (+10) | 1 | Aetherscrye Goggles |
| 244 | needs primitive: skill, utility or out-of-combat benefit (+10 Survival Tests) | 1 | Calixis Survival Kit |
| 245 | needs primitive: skill, utility or out-of-combat benefit (+10 Trade (Copyist) Tests) | 1 | Auto Quill |
| 246 | needs primitive: skill, utility or out-of-combat benefit (+10 Trade Tests) | 1 | Auto Quill |
| 247 | needs primitive: skill, utility or out-of-combat benefit (+20 Social Skill Tests, by the text's content) | 1 | Blasphemous Texts |
| 248 | needs primitive: skill, utility or out-of-combat benefit (Charm test audience multiplied by ten) | 1 | Bend Mortal Minds |
| 249 | needs primitive: skill, utility or out-of-combat benefit (counts as a Wolf Pelt: Intimidate, Fellowship with Space Marines, Follower Loyalty) | 1 | Great Wolf Pelt |
| 250 | needs primitive: skill, utility or out-of-combat benefit (daemon-summoning ritual tests) | 1 | Castirian Soul Cage |
| 251 | needs primitive: skill, utility or out-of-combat benefit (proximity alarm) | 1 | Screamers |
| 252 | needs primitive: skill, utility or out-of-combat benefit (warp navigation tests) | 1 | Prognosticator |
| 253 | needs primitive: smoke cloud (Smoke) | 1 | Blind Grenade |
| 254 | needs primitive: summon on the bearer's death (Blue Horrors) | 1 | Ecstatic Duplication |
| 255 | needs primitive: thrown dust cloud (Smoke) with psychic test modifiers inside it | 1 | Glimmerstone |
| 256 | needs primitive: thrown-weapon miss scatter (Bomb and Incendiary Miss Locations table) | 1 | Incendiary |
| 257 | needs primitive: toxin on hit (Very Hard Toughness Test or 2d10 wounds ignoring Armour and Toughness Bonus) | 1 | Barbed Ring/Venom Nail |
| 258 | needs primitive: toxin on hit (loaded toxins) | 1 | Æthéme Blade |
| 259 | needs primitive: toxin with delayed sleep (1d10 minutes) | 1 | Sleep Dust |
| 260 | needs primitive: variable damage multiplier (Unstable) | 1 | Morgauth Burn Caster |
| 261 | needs primitive: weapon cannot parry (Unwieldy) (melee as a chain knife) | 1 | Narthecium |
| 262 | needs primitive: weapon jam and breakage tests (re-roll) | 1 | Syckle Oil |
| 263 | source: Armour Points Varies (category row, no values) | 1 | Primitive Armour |
| 264 | source: Armour Points cell 8/10 without its location split in the recovered text | 1 | Astartes Power Armour |
| 265 | source: Gauss quality rule not in the recovered text | 1 | Gauss Cannon |
| 266 | source: Legion Power Armour abilities given in another section (Mantle of Hate is that armour with upgrades) | 1 | Mantle of Hate |
| 267 | source: Shock quality rule not in the recovered text | 1 | Toxic Shock Blaster |
| 268 | source: row holds only its table cells (combat servitor profile given in another chapter) | 1 | Servitor (Combat) |
| 269 | source: rule given in another chapter (Chaos Armour, Chapter XIV) | 1 | Chaos Armour |
| 270 | source: rule given in another chapter (Daemon Weapons, Chapter XIV) | 1 | Daemon Weapon |
| 271 | source: rule given in another chapter (Grapplehawk, p.375) | 1 | Grapplehawk |
<!-- end generated -->


The kernel parity tests (`tests/test_codex_recovered_warhammer.py`) fight each converted weapon (the control hobgoblin wields it at the fixture attack +5, Strength Bonus 3) each converted armour (worn by the control evoker) and each converted mutation (borne by the control hobgoblin with the fixture characteristics, all 41, and the least legal roll of each change) for up to three rounds, and require identical turns on the Python reference and the Rust kernel.
