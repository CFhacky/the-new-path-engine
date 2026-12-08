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

All 18 converted spells match exactly one registry row. Nine of them were not executable before: Barkskin, Divine Favor, Fireball, Heal, Mage Armor, Resistance, Scorching Ray, Shield and Shield of Faith. The other nine already had SRD adapters and now have a second, agreeing source. The checked-in registry's 3.5 spell family now reads 19 source matches, 9 D35E conversions, 577 rows awaiting an adapter and 1,264 rows without full text.

## Results

Regenerate the tables with `python scripts/d35e_import.py --markdown`.

A **source gap** is an entry whose effect exists only in the description. D35E carries no structured payload for it, so no engine primitive would unlock it without reading prose. An **engine gap** is a structured field with no engine operation. Each failing entry is tagged with the first gap it hits, so unlocking a primitive can expose a later one.

| Pack | Entries | Converted | Source gap | Engine gap |
|---|---:|---:|---:|---:|
| spells | 673 | 18 | 605 | 50 |

| Rank | Missing primitive | Entries blocked | Examples |
|---:|---|---:|---|
| 1 | buff on an ally at range | 11 | Bane; Bear's Endurance, Mass; Bless; Bull's Strength, Mass |
| 2 | damage type negative energy | 8 | Harm; Inflict Critical Wounds; Inflict Critical Wounds, Mass; Inflict Light Wounds |
| 3 | ability score modifier | 7 | Bear's Endurance; Bull's Strength; Cat's Grace; Eagle's Splendor |
| 4 | damage over a duration | 7 | Acid Arrow; Acid Fog; Call Lightning; Chaos Hammer |
| 5 | area healing of allies | 4 | Cure Critical Wounds, Mass; Cure Light Wounds, Mass; Cure Moderate Wounds, Mass; Cure Serious Wounds, Mass |
| 6 | untyped damage | 4 | Disintegrate; Horrid Wilting; Inflict Moderate Wounds, Mass; Inflict Serious Wounds, Mass |
| 7 | damage type negative levels | 2 | Energy Drain; Enervation |
| 8 | buff level formula | 1 | Aid |
| 9 | damage type fire/divine | 1 | Flame Strike |
| 10 | damage type positive energy | 1 | Disrupt Undead |
| 11 | duration ending on first use | 1 | Guidance |
| 12 | multiple damage parts | 1 | Ice Storm |
| 13 | ranged healing of allies | 1 | Heal, Mass |
| 14 | skill modifier | 1 | Heroism |

Converted and kernel-checked: Acid Splash, Barkskin, Burning Hands, Cone of Cold, Cure Critical Wounds, Cure Light Wounds, Cure Minor Wounds, Cure Moderate Wounds, Cure Serious Wounds, Divine Favor, Fireball, Heal, Mage Armor, Ray of Frost, Resistance, Scorching Ray, Shield, Shield of Faith.


## Reading the spell numbers

D35E is far less structured than its pack sizes suggest. Of 673 spells, 608 have actionType `other`, only 45 carry damage parts, and 27 link a common buff. The remaining 601 hold their effect only in the description: save-or-condition, summoning, divination, terrain and the like. Converting those needs either a prose reader (ruled out here) or per-spell transcription of the kind `combat_spells.py` already does.

For the engine, the high-value structured gaps are:

- applying a buff to an ally at range, which needs an ally target for `mod` (the engine's `other` means opponent)
- negative-energy damage that heals undead
- ability-score modifiers
- damage that repeats over a duration
