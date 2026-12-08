# D35E import

The Foundry VTT D&D 3.5 system (github.com/Rughalt/D35E) ships its SRD content as machine-readable packs. They are vendored in `vendor/d35e/` at upstream commit `54b36da4d194ab732c8a03d6762a468c362f2b08` (master, 17 January 2022). The upstream LICENSE.txt, OGL.txt and CREDITS.md sit beside them. `vendor/d35e/UPSTREAM.json` records the commit and a SHA-256 for every pack. All packs are byte-for-byte upstream copies except `bestiary.db`. That file is 56 MB, so it is stored as `bestiary.db.gz` (gzip -9 -n, 7 MB) to stay under GitHub's 50 MB warning. Its digest is of the uncompressed bytes. The loader refuses any pack whose bytes no longer match the pinned digest.

`scripts/d35e_import.py` converts the records into the engine's existing rule and effect definitions (scripts/abilities.py). It does not interpret prose and uses no LLM translation. It reads only structured fields:

- **Roll formulas.** A parser for Foundry roll syntax handles `@cl`, `@sl`, `@critMult` and `@item.level`, the functions `min`, `max`, `floor`, `ceil`, `round` and `abs`, and dice with a computed count such as `(min(10, @cl))d6`. It evaluates the formula at the cast's caster level to engine dice text (`NdS+K`). Other variables, such as `@abilities.str.mod`, and mixed dice pools are reported as gaps, not guessed.
- **Damage parts and types.** It reads the label, or the newer `energy-<type>` id when the label is blank.
- **Save line.** `Reflex half` sets the save and the half flag. A save that `negates` sets the save without half. `partial` is a gap.
- **Measured templates.** A circle becomes a radius burst centred on the target in range, or on the caster when the range is touch or personal. A cone becomes the engine's cone.
- **Range units.** Close, medium, long, feet, touch and personal.
- **Durations.** Fixed or per-level rounds, minutes and hours.
- **Actions.** `rsak` and `msak` become touch attack profiles. A ray takes SR through `ray_cl`. `heal` becomes a self heal. `spellsave` becomes energy with a save.
- **Buffs.** A spell's `specialActions` that create a `commonbuffs` record bring that buff's `changes` in as `mod` effects. Attack maps to `accuracy`, damage to `bonus`, the AC subtypes to `ac`, and saves to `fort`, `ref` and `will`, each lasting the spell's duration.

Converted spells use the same cast contract as `scripts/combat_spells.py`: explicit caster level, spell level, Concentration, a slot cost, and an attack bonus or save DC when the spell needs one. A sheet asks for one like this:

    "Fireball": {"d35e": "Fireball",
      "params": {"level": 7, "spell_level": 3, "concentration": 10, "cost": {"slot3": 1}, "dc": 16}}

Compilation records a receipt with the pack, commit and a digest of the D35E record.

One record is complete only up to a caster level. D35E stores Scorching Ray as a single 4d6 ray, and the extra rays are prose, so casts above caster level 6 are refused (`COMPLETE_TO_LEVEL`). Upstream data errors are not patched. For example, Delayed Blast Fireball's damage is `(@cl)` with a size-0 template, and it fails as damage over a duration.

## Verification

`tests/test_d35e_import.py`:

- checks every vendored pack against its pinned digest
- unit-tests the formula parser
- cross-checks the D35E conversion against the existing hand-written adapters at caster levels 3, 9 and 17. Cure Light and Cure Serious Wounds, Burning Hands, Cone of Cold and Ray of Frost produce identical effect fields.
- compiles every converted spell onto the evoker control sheet. For three seeds it plays the caster's first turn against the control hobgoblin on the Python reference and on the Rust kernel, and requires identical logs and states.

All 18 converted spells match. The test also runs in the Windows kernel workflow.

## Codex binding

`scripts/corpus_coverage.py` reports a converted spell as `d35e_converted` when its D&D 3.5 `SRD 3.5` Codex spell row had no adapter. `scripts/codex_bindings.py` offers the same spells as bind candidates when a sheet lists the feature and supplies cast parameters. It requires exactly one matching SRD 3.5 spell row, and existing adapters keep priority.

All 18 converted spells match exactly one registry row. Nine of them were not executable before: Barkskin, Divine Favor, Fireball, Heal, Mage Armor, Resistance, Scorching Ray, Shield and Shield of Faith. The other nine already had SRD adapters and now have a second, agreeing source. Five Epic Level Handbook feat rows also become executable through converted D35E feats (see below). The checked-in registry's 3.5 spell family now reads 19 source matches, 9 D35E conversions, 577 rows awaiting an adapter and 1,264 rows without full text.

## Feats, common buffs and conditions

A feat's or common buff's `changes` become an `initial` rule of `mod` effects lasting the encounter. A buff formula that reads `@item.level` takes the record's own level, or the sheet's `level` parameter. A sheet opts in explicitly:

    "Epic Reflexes": {"d35e": "Epic Reflexes", "pack": "feats"},
    "Barkskin (active)": {"d35e": "Barkskin", "pack": "commonbuffs", "params": {"level": 12}}

Feats are never bound automatically. A sheet's saves and AC may already include a feat, and binding it again would count it twice. Coverage counts the five epic feats that the Codex lists under the Epic Level Handbook. The SRD saves feats already had adapters.

Common buffs are the state a spell leaves behind, not the spell itself, so they do not bind to Codex spell rows. D35E data is taken as it stands. For example, its "Guidance - Skill Bonus" buff records a save bonus.

The parity test gives each converted feat and buff to both the evoker and the hobgoblin, then plays the hobgoblin's opening attack on both engines.

D35E conditions are journal pages with no structured payload. Seven are bound by name to the engine state that already represents them: `flat_footed`, `prone`, `staggered`, `stun`, `unconscious`, `invisible` and the `hold` grapple. A test checks that each key exists in both the Python reference and native/src/turn.rs. This is a name binding, not a proof of every clause of the condition. The other 31 conditions are listed after the ranked table.

## Bestiary

`creature_card(name, defense=...)` builds an engine sheet card from a D35E bestiary record:

- **Stored totals:** HP, AC, touch AC, saves, BAB, initiative and spell resistance.
- **Energy resistance and immunity:** go into the sheet's `resistance`.
- **Each melee attack item:** becomes a `profile`. The attack and damage arithmetic is a port of D35E's own NPC `rollAttack` and `rollDamage` (module/item/entity.js at the pinned commit). It covers:
  - ability modifier, size, BAB, and the general and melee bonuses
  - enhancement, masterwork, the −4 non-proficient penalty and energy drain
  - the secondary natural attack penalty (−5, or −2 with Multiattack)
  - damage ability multipliers: ×0.5 for secondary attacks, ×1.5 for a lone primary natural attack, and the item's two-handed multiplier
  - `sizeRoll` and `sizeNaturalRoll` damage, ported from `lib.js` and `config.js`
  - extra energy damage parts, which become riders
- **Each full-attack item:** becomes a full-round rule of those profiles, each swung `count` times with D35E's `[0] + attackParts` offsets.

The card leaves two things to the caller:

- **Hybrid Parry (`defense`).** D35E has none, and no general 3.5-to-GURPS defense conversion is approved ([GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md)). The caller supplies a sourced value, or a labelled fixture.
- **Coverage review.** `reviewed` stays false until someone checks the card.

Everything else in the record is listed under `omitted`, following the control-sheet convention, and counted in the second table above:

- damage reduction
- flight, swim and climb speeds
- breath weapons and other save-based attacks
- spell-like abilities
- ranged and carried-weapon attacks
- vulnerability, regeneration and fast healing

D35E stores DR on the type or feat item's `damageReduction`, and the converter reads it from there. The sheet's `dr` field is the hybrid armor DR, so 3.5 DR with a bypass is never folded into it.

The parity test compiles every converted creature with the fixture defense 10. It plays the creature's first attack, and its full attack, against the control hobgoblin on both engines. That is 1,191 turns, all identical.

D35E's statblocks are a game system's reconstruction and do not always agree with the printed book:

- **Dire Rat.** Will is +1 (base 0, Wis +1), against the control sheet's MM1 +3. Its bite is +1, because D35E lists no Weapon Finesse and attacks with Strength, against MM1 +4.
- **Ogre.** The greatclub is +7, against MM1 +8. D35E omits Weapon Focus.
- **Owlbear.** D35E marks the claws secondary and the bite primary, the reverse of MM1.

The converter takes the record as it stands. A creature used in a campaign scene still needs the coverage review the `reviewed` flag stands for.

**Codex binding.** A creature binds only to rows from the SRD's books: MM1, and the Epic Level Handbook rows under both its family spellings. Same-named creatures from other books are different statblocks. 289 MM1 and ELH creature rows and 33 epic monster rows become `d35e_converted`.

## The other packs

Every pack goes through the same routing, which looks at a record's structured content rather than its pack:

- **Spell-type records** (spell-like abilities, psionic powers and class spells) use the spell converter. A sheet names the pack: `{"d35e": "...", "pack": "spell-like-abilities", "params": {...}}`.
- **Any record with `changes`** uses the modifier converter. That covers magic items, enhancements, racial features, templates and class abilities. Many of these fail on ability-score, skill or speed modifiers.
- **Weapon and attack records** outside a creature become a `profile` for a wielder. The sheet supplies the attack total and damage bonus: `"params": {"attack": 7, "damage_bonus": 4}`. This follows the control sheets' weapon convention, using the record's Medium dice, threat range, multiplier and handedness. Ranged weapons, enhanced weapons and weapons with extra damage are tagged.
- **Armor** is tagged. The engine has no maximum Dexterity or armor check penalty, and a sheet's AC total already includes worn armor.
- **Records that hold no combat rule** are counted as source gaps by kind: loot, materials, damage-type definitions, class progressions, roll tables, journals, macros and scenes.

The kernel parity test runs every converted record from every pack. Spells are cast by the evoker. Modifiers are held by both units. Weapons and natural attacks are swung by the hobgoblin.

## Results

The tables between the generated markers come from `python scripts/d35e_import.py --markdown`. A test fails when they drift from the converter.

A **source gap** is an entry whose effect exists only in the description. D35E carries no structured payload for it, so no engine primitive would unlock it without reading prose. An **engine gap** is a structured field with no engine operation. Each failing entry is tagged with the first gap it hits, so unlocking a primitive can expose a later one.

<!-- generated: python scripts/d35e_import.py --markdown -->
| Pack | Entries | Converted | Source gap | Engine gap |
|---|---:|---:|---:|---:|
| armors-and-shields | 18 | 0 | 0 | 18 |
| bestiary | 645 | 599 | 28 | 18 |
| class-abilities | 129 | 0 | 97 | 32 |
| classes | 33 | 0 | 31 | 2 |
| commonauras | 1 | 0 | 1 | 0 |
| commonbuffs | 37 | 17 | 0 | 20 |
| conditions | 38 | 7 | 0 | 31 |
| damage-types | 21 | 0 | 21 | 0 |
| documentation | 3 | 0 | 3 | 0 |
| enhancements | 89 | 0 | 74 | 15 |
| feats | 388 | 9 | 358 | 21 |
| item-roll-tables | 4 | 0 | 4 | 0 |
| itembuffs | 1 | 0 | 0 | 1 |
| items | 130 | 0 | 130 | 0 |
| magic-items | 636 | 28 | 522 | 86 |
| materials | 17 | 0 | 17 | 0 |
| minion-classes | 4 | 0 | 0 | 4 |
| minions | 12 | 0 | 12 | 0 |
| natural-attacks | 14 | 11 | 0 | 3 |
| powers | 441 | 1 | 439 | 1 |
| racial-abilities | 41 | 1 | 29 | 11 |
| racial-hd | 15 | 0 | 10 | 5 |
| racialfeatures | 32 | 0 | 1 | 31 |
| roll-tables | 47 | 0 | 47 | 0 |
| sample-chars | 0 | 0 | 0 | 0 |
| sample-macros | 2 | 0 | 2 | 0 |
| scenes | 1 | 0 | 1 | 0 |
| spell-like-abilities | 62 | 1 | 57 | 4 |
| spell-school-domain | 43 | 0 | 41 | 2 |
| spells | 673 | 18 | 605 | 50 |
| srd-rules | 4 | 0 | 4 | 0 |
| templates | 11 | 0 | 0 | 11 |
| traps | 1 | 0 | 1 | 0 |
| weapons-and-ammo | 85 | 49 | 5 | 31 |

| Rank | Missing primitive | Entries blocked | Examples |
|---:|---|---:|---|
| 1 | ability score modifier | 53 | Aasimar; Ability Bonus (Cha); Ability Bonus (Cha); Ability Bonus (Con) |
| 2 | armor item (max Dex and check penalty) | 49 | Absorbing Shield; Adamantine Breastplate; Antimagic Armor; Armor of Arrow Attraction |
| 3 | ranged weapon attack | 42 | Adamantine Dagger; Assassin's Dagger; Blowgun; Bolas |
| 4 | skill modifier | 28 | Acrobatic; Agile; Alertness; Animal Affinity |
| 5 | weapon enhancement or extra damage | 28 | Chaosbringer; Everwhirling Chain; Finaldeath; Flame Tongue |
| 6 | speed modifier | 15 | Burst; Dwarf, Deep; Dwarf, Hill; Dwarf, Mountain |
| 7 | buff on an ally at range | 12 | Bane; Bear's Endurance, Mass; Bless; Bless |
| 8 | spell resistance modifier | 11 | Celestial Creature; Diamond Soul; Familiar Spell Resistance; Fiendish Creature |
| 9 | attack damage type Touch | 10 | Caller in Darkness; Dread Wraith; Greater Shadow; Phane |
| 10 | damage type negative energy | 8 | Harm; Inflict Critical Wounds; Inflict Critical Wounds, Mass; Inflict Light Wounds |
| 11 | hit point or miscellaneous modifier | 8 | Backstabber; Elemental*; Fortification; Ghost |
| 12 | save-based special attack | 8 | Breath Weapon (Cone); Breath Weapon (Ray); Corrupting Gaze; Dominate |
| 13 | attack action special | 7 | Bardic Music; Burst; Defensive Stance; Mind Blade |
| 14 | damage over a duration | 7 | Acid Arrow; Acid Fog; Call Lightning; Chaos Hammer |
| 15 | swarm damage | 7 | Bat Swarm; Centipede Swarm; Hellwasp Swarm; Locust Swarm |
| 16 | power points | 6 | Maenad; Phrenic; Ring of Epic Psionics IX; Ring of Epic Psionics V |
| 17 | attack action other | 5 | Detect Evil; Detect Good; Psychic Strike; Remove Disease |
| 18 | hit point modifier | 5 | Aid; Construct*; Epic Toughness; Toughness |
| 19 | untyped damage | 5 | Disintegrate; Horrid Wilting; Horrid Wilting; Inflict Moderate Wounds, Mass |
| 20 | area healing of allies | 4 | Cure Critical Wounds, Mass; Cure Light Wounds, Mass; Cure Moderate Wounds, Mass; Cure Serious Wounds, Mass |
| 21 | formula syntax | 3 | Incorporeal Touch; Surging Euhporia; Unarmed Strike (Monk) |
| 22 | formula variable @classes.soulknife.level | 3 | Mind Blade (Bastard Sword, Melee); Mind Blade (Longsword, Melee); Mind Blade (Sword, Melee) |
| 23 | formula variable @enhancement | 3 | Armor Class (Deflection); Armor Class (Other); Natural Armor Bonus |
| 24 | modifier psionic. | 3 | Ring of Epic Psionics VI; Ring of Epic Psionics VII; Ring of Epic Psionics VIII |
| 25 | attack action heal | 2 | Lay on Hands; Wholeness of Body |
| 26 | attack damage type negative | 2 | Corrupting Touch; Lich Touch Attack |
| 27 | buff level formula | 2 | Aid; Aid |
| 28 | damage type negative levels | 2 | Energy Drain; Enervation |
| 29 | formula variable @abilities.cha.mod | 2 | Dark Blessing; Divine Grace |
| 30 | initiative modifier | 2 | Improved Initiative; Superior Initiative |
| 31 | modifier spells.spells.spellbooks.primary.spells.spell6.bonus | 2 | Ring of Epic Wizardry VI; Ring of Epic Wizardry VII |
| 32 | attack action  | 1 | Thousand Faces |
| 33 | attack action msak | 1 | Quivering Palm |
| 34 | attack damage type Ability Damage | 1 | Draining Touch |
| 35 | casting time 1  | 1 | Energy Ray |
| 36 | damage type fire/divine | 1 | Flame Strike |
| 37 | damage type positive energy | 1 | Disrupt Undead |
| 38 | duration ending on first use | 1 | Guidance |
| 39 | fast healing | 1 | Fast Healing |
| 40 | flat attack damage | 1 | Gibbering Mouther |
| 41 | formula variable @classes.dwarvenDefender.level | 1 | Dwarven Defender |
| 42 | formula variable @classes.monk.level | 1 | Monk |
| 43 | formula variable @item.levels | 1 | Animal Companion |
| 44 | grapple modifier | 1 | Improved Grapple |
| 45 | modifier prestigeCl.arcaneCl | 1 | Bonus Arcane Spellcaster Level |
| 46 | modifier prestigeCl.divineCl | 1 | Bonus Divine Spellcaster Level |
| 47 | modifier spells.spells.spellbooks.primary.spells.spell5.bonus | 1 | Ring of Epic Wizardry V |
| 48 | modifier spells.spells.spellbooks.primary.spells.spell8.bonus | 1 | Ring of Epic Wizardry VIII |
| 49 | modifier spells.spells.spellbooks.primary.spells.spell9.bonus | 1 | Ring of Epic Wizardry IX |
| 50 | multiple damage parts | 1 | Ice Storm |
| 51 | physical damage from a spell | 1 | Crystal Shard |
| 52 | ranged healing of allies | 1 | Heal, Mass |
| 53 | turn undead | 1 | Extra Turning |

Features left out of converted creatures (each creature counted once per feature, listed in its card's `omitted`):

| Rank | Missing primitive | Creatures |
|---:|---|---:|
| 1 | damage reduction | 258 |
| 2 | movement mode fly | 231 |
| 3 | save-based special attack | 192 |
| 4 | movement mode swim | 114 |
| 5 | energy vulnerability | 91 |
| 6 | spells and spell-like abilities | 90 |
| 7 | carried weapon item | 72 |
| 8 | movement mode climb | 50 |
| 9 | fast healing | 38 |
| 10 | full attack: ranged weapon attack | 33 |
| 11 | ranged weapon attack | 33 |
| 12 | attack type misc | 20 |
| 13 | regeneration | 16 |
| 14 | attack action other | 14 |
| 15 | ranged touch special attack | 5 |
| 16 | full attack: ranged touch special attack | 4 |
| 17 | attack type racialAbility | 1 |
| 18 | full attack: attack type misc | 1 |
| 19 | full attack: more than 64 swings with one profile | 1 |

Converted armors-and-shields: none.

Converted bestiary: 599 creatures (see `--json`).

Converted class-abilities: none.

Converted classes: none.

Converted commonauras: none.

Converted commonbuffs: Bane, Barkskin, Bless, Divine Favor, Guidance - Attack Bonus, Guidance - Save Bonus, Guidance - Skill Bonus, Haste, Inertial Armor, Inspire Courage, Inspire Greatness, Inspire Heroics, Mage Armor, Resistance, Shield, Shield of Faith, Slow.

Conditions bound to engine state: Flat-Footed, Grappling, Invisible, Prone, Staggered, Stunned, Unconscious.

Conditions with no engine state: Ability Damaged, Ability Drained, Blinded, Blown Away, Checked, Confused, Cowering, Dazed, Dazzled, Dead, Deafened, Disabled, Dying, Energy Drained, Entangled, Exhausted, Fascinated, Fatigued, Frightened, Helpless, Incorporeal, Knocked Down, Nauseated, Panicked, Paralyzed, Petrified, Pinned, Shaken, Sickened, Stable, Turned.

Converted damage-types: none.

Converted documentation: none.

Converted enhancements: none.

Converted feats: Armor Skin, Epic Fortitude, Epic Prowess, Epic Reflexes, Epic Will, Great Fortitude, Improved Natural Armor, Iron Will, Lightning Reflexes.

Converted item-roll-tables: none.

Converted itembuffs: none.

Converted items: none.

Converted magic-items: Adamantine Battleaxe, Bracers of Armor +1, Bracers of Armor +2, Bracers of Armor +3, Bracers of Armor +4, Bracers of Armor +5, Bracers of Armor +6, Bracers of Armor +7, Bracers of Armor +8, Bracers of Defenselessness, Bracers of Epic Armor +11, Bracers of Epic Armor +12, Bracers of Epic Armor +13, Bracers of Epic Armor +14, Bracers of Epic Armor +15, Cloak of Epic Resistance +10, Cloak of Epic Resistance +6, Cloak of Epic Resistance +7, Cloak of Epic Resistance +8, Cloak of Epic Resistance +9, Cloak of Resistance +1, Cloak of Resistance +2, Cloak of Resistance +3, Cloak of Resistance +4, Cloak of Resistance +5, Luck Blade, Masterwork Cold Iron Longsword, Quarterstaff of Alacrity.

Converted materials: none.

Converted minion-classes: none.

Converted minions: none.

Converted natural-attacks: Bite, Claw, Gore, Hoof, Slam, Slap, Sting, Tail, Talon, Tentacle, Wing.

Converted powers: Inertial Armor.

Converted racial-abilities: Chitin (No Type).

Converted racial-hd: none.

Converted racialfeatures: none.

Converted roll-tables: none.

Converted sample-chars: none.

Converted sample-macros: none.

Converted scenes: none.

Converted spell-like-abilities: Cure Serious Wounds.

Converted spell-school-domain: none.

Converted spells: Acid Splash, Barkskin, Burning Hands, Cone of Cold, Cure Critical Wounds, Cure Light Wounds, Cure Minor Wounds, Cure Moderate Wounds, Cure Serious Wounds, Divine Favor, Fireball, Heal, Mage Armor, Ray of Frost, Resistance, Scorching Ray, Shield, Shield of Faith.

Converted srd-rules: none.

Converted templates: none.

Converted traps: none.

Converted weapons-and-ammo: Armor Spikes, Bastard Sword, Battleaxe, Bayonet, Dire Flail, Dwarven Urgrosh, Dwarven Waraxe, Falchion, Flail, Gauntlet, Glaive, Gnome Hooked Hammer, Greataxe, Greatclub, Greatsword, Guisarme, Halberd, Handaxe, Heavy Flail, Heavy Mace, Heavy Pick, Kama, Kukri, Lance, Light Mace, Light Pick, Longspear, Longsword, Morningstar, Nunchaku, Orc Double Axe, Punching Dagger, Quarterstaff, Ranseur, Rapier, Sap, Scimitar, Scythe, Shield Spikes (Heavy), Shield Spikes (Light), Shortsword, Siangham, Sickle, Spiked Chain, Spiked Gauntlet, Two-Bladed Sword, Unarmed Strike, Warhammer, Whip.
<!-- end generated -->

## Reading the spell numbers

D35E is far less structured than its pack sizes suggest. Of 673 spells, 608 have actionType `other`, only 45 carry damage parts, and 27 link a common buff. The remaining 601 hold their effect only in the description: save-or-condition, summoning, divination, terrain and the like. Converting those needs either a prose reader (ruled out here) or per-spell transcription of the kind `combat_spells.py` already does.

For the engine, the high-value structured gaps are:

- applying a buff to an ally at range, which needs an ally target for `mod` (the engine's `other` means opponent)
- negative-energy damage that heals undead
- ability-score modifiers
- damage that repeats over a duration
