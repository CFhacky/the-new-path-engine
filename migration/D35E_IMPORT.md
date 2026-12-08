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

## Results

The tables between the generated markers come from `python scripts/d35e_import.py --markdown`. A test fails when they drift from the converter.

A **source gap** is an entry whose effect exists only in the description. D35E carries no structured payload for it, so no engine primitive would unlock it without reading prose. An **engine gap** is a structured field with no engine operation. Each failing entry is tagged with the first gap it hits, so unlocking a primitive can expose a later one.

<!-- generated: python scripts/d35e_import.py --markdown -->
| Pack | Entries | Converted | Source gap | Engine gap |
|---|---:|---:|---:|---:|
| bestiary | 645 | 599 | 28 | 18 |
| commonbuffs | 37 | 17 | 0 | 20 |
| conditions | 38 | 7 | 0 | 31 |
| feats | 388 | 9 | 358 | 21 |
| spells | 673 | 18 | 605 | 50 |

| Rank | Missing primitive | Entries blocked | Examples |
|---:|---|---:|---|
| 1 | ability score modifier | 20 | Augmented Summon; Bear's Endurance; Bear's Endurance; Bull's Strength |
| 2 | skill modifier | 15 | Acrobatic; Agile; Alertness; Animal Affinity |
| 3 | buff on an ally at range | 11 | Bane; Bear's Endurance, Mass; Bless; Bull's Strength, Mass |
| 4 | attack damage type Touch | 10 | Caller in Darkness; Dread Wraith; Greater Shadow; Phane |
| 5 | damage type negative energy | 8 | Harm; Inflict Critical Wounds; Inflict Critical Wounds, Mass; Inflict Light Wounds |
| 6 | damage over a duration | 7 | Acid Arrow; Acid Fog; Call Lightning; Chaos Hammer |
| 7 | swarm damage | 7 | Bat Swarm; Centipede Swarm; Hellwasp Swarm; Locust Swarm |
| 8 | area healing of allies | 4 | Cure Critical Wounds, Mass; Cure Light Wounds, Mass; Cure Moderate Wounds, Mass; Cure Serious Wounds, Mass |
| 9 | hit point modifier | 4 | Aid; Epic Toughness; Toughness; Virtue |
| 10 | untyped damage | 4 | Disintegrate; Horrid Wilting; Inflict Moderate Wounds, Mass; Inflict Serious Wounds, Mass |
| 11 | damage type negative levels | 2 | Energy Drain; Enervation |
| 12 | initiative modifier | 2 | Improved Initiative; Superior Initiative |
| 13 | speed modifier | 2 | Burst; Speed of Thought |
| 14 | buff level formula | 1 | Aid |
| 15 | damage type fire/divine | 1 | Flame Strike |
| 16 | damage type positive energy | 1 | Disrupt Undead |
| 17 | duration ending on first use | 1 | Guidance |
| 18 | fast healing | 1 | Fast Healing |
| 19 | flat attack damage | 1 | Gibbering Mouther |
| 20 | formula syntax | 1 | Surging Euhporia |
| 21 | grapple modifier | 1 | Improved Grapple |
| 22 | multiple damage parts | 1 | Ice Storm |
| 23 | power points | 1 | Wild Talent |
| 24 | ranged healing of allies | 1 | Heal, Mass |
| 25 | spell resistance modifier | 1 | Improved Spell Resistance |
| 26 | turn undead | 1 | Extra Turning |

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

Converted bestiary: 599 creatures (see `--json`).

Converted commonbuffs: Bane, Barkskin, Bless, Divine Favor, Guidance - Attack Bonus, Guidance - Save Bonus, Guidance - Skill Bonus, Haste, Inertial Armor, Inspire Courage, Inspire Greatness, Inspire Heroics, Mage Armor, Resistance, Shield, Shield of Faith, Slow.

Conditions bound to engine state: Flat-Footed, Grappling, Invisible, Prone, Staggered, Stunned, Unconscious.

Conditions with no engine state: Ability Damaged, Ability Drained, Blinded, Blown Away, Checked, Confused, Cowering, Dazed, Dazzled, Dead, Deafened, Disabled, Dying, Energy Drained, Entangled, Exhausted, Fascinated, Fatigued, Frightened, Helpless, Incorporeal, Knocked Down, Nauseated, Panicked, Paralyzed, Petrified, Pinned, Shaken, Sickened, Stable, Turned.

Converted feats: Armor Skin, Epic Fortitude, Epic Prowess, Epic Reflexes, Epic Will, Great Fortitude, Improved Natural Armor, Iron Will, Lightning Reflexes.

Converted spells: Acid Splash, Barkskin, Burning Hands, Cone of Cold, Cure Critical Wounds, Cure Light Wounds, Cure Minor Wounds, Cure Moderate Wounds, Cure Serious Wounds, Divine Favor, Fireball, Heal, Mage Armor, Ray of Frost, Resistance, Scorching Ray, Shield, Shield of Faith.
<!-- end generated -->

## Reading the spell numbers

D35E is far less structured than its pack sizes suggest. Of 673 spells, 608 have actionType `other`, only 45 carry damage parts, and 27 link a common buff. The remaining 601 hold their effect only in the description: save-or-condition, summoning, divination, terrain and the like. Converting those needs either a prose reader (ruled out here) or per-spell transcription of the kind `combat_spells.py` already does.

For the engine, the high-value structured gaps are:

- applying a buff to an ally at range, which needs an ally target for `mod` (the engine's `other` means opponent)
- negative-energy damage that heals undead
- ability-score modifiers
- damage that repeats over a duration
