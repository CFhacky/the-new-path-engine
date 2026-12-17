# Codex 3.5 spells: `codex_dnd35_spell`

`scripts/importers/codex_dnd35_spell.py` turns 3.5 `spell` and `epic_spell`
rows from the private Codex export into engine rules that a caster can use in a
fight. It handles only the rows that no earlier adapter converts: D35E, PRC8,
TemplePlus and the pinned SRD adapters still own Fireball, Magic Missile, Cure
Light Wounds and the rest, and `codex_converted` returns false for those rows.

The export text stays private. `scripts/importers/data/codex_dnd35_spell/rules.json`
holds, for each row, the sha256 of its full text and either an engine rule
template or a named gap. Nothing from the spell prose is committed.

## Casting contract

Each converted row compiles through the same cast contract that D35E spells use:

```python
from scripts.importers import codex_dnd35_spell as c
rule, receipt = c.compile_entry("Freezing Sphere", 11, spell_level=6,
                                concentration=14, cost={"slot6": 1}, dc=19)
```

`level` is the caster level. It drives dice that scale per level and their caps,
range in feet, and duration. `dc` is required when the rule has a saving throw,
`attack` when it has an attack roll, and `energy` when the spell lets the caster
choose the energy type (for example Energy Vortex). If any of these is missing
or not wanted, the call raises an error. `c.casting(receipt)` gives the
`castings` entry the roster uses for concentration.

## Fighting with them

```sh
python scripts/importers/codex_dnd35_spell.py --sheet "Freezing Sphere,Haste,Chain Lightning" --level 11 --out my-caster.json
```

This writes an evoker-based sheet with those spells as abilities (listed ahead
of the quarterstaff, so the automatic fighter casts them) and with slot pools
for them. `fight.py` cannot load `.json` sheets until #225 merges, and the
inlined rules carry no Concentration data (`castings`), which a cast needs:
use the `codex_spell` sheet key below once #225 is in.
A touch-attack spell (Ice Dagger, the rays) needs the target's hybrid Dodge;
against the hobgoblin or a D35E creature, which have none, every declaration
is rejected with "hybrid Dodge unresolved", so put such spells after the area
and save spells, or fight a target that has a Dodge.
`--check <engine_data.json>` checks every committed digest against the export.

When #225 merges, `scripts/importers/__init__.py` needs this `SHEET_KEYS` entry
so that a sheet can name rows directly:

```python
"codex_spell": (lambda name, level, **kw: codex_dnd35_spell.compile_entry(name, level, **kw),
                {"book", "family"}, True),
```

## Gaps

A gap records what the engine would need before the spell could be translated
faithfully. Approximations are not used. The most common gaps are utility and
divination spells that have no combat effect, casting times longer than a
round, summoned creatures, compulsions, persistent areas and walls, and damage
outside the six energy types. Another engine limit also comes up: each effect
rolls its own save and spell-resistance check, so a spell that does several
things on one save is recorded as a gap. Most epic rows in the export are seed
descriptions or OCR text with no usable mechanics. A seed is recorded as needing
epic spell development; a developed epic spell as needing epic spellcasting (a
Spellcraft check against the spell's DC, taken from reference/epic_spell_index.json)
plus whatever its effect needs.

A spell cast as an immediate action that answers an attack (Wings of Cover)
is a `before` reaction that cancels the attack. A mass buff applies to the
caster, as Bless does. A summon longer than the engine's 100,000-round limit
(Otyugh Swarm, Shambler: seven days) is held at the limit and lists that
under `omitted`.

A mass curse with no saving throw (Curse of Impending Blades, Mass) applies its
penalty to the one opponent and lists the burst under `omitted`. A spell that
grants several skill bonuses (Essence of the Raptor) is one modifier per
skill; what it grants outside the engine vocabulary (speed, scent, swim
speed) is listed under `omitted`.

A mass buff whose row only says it "functions like" a single-target spell
(Bull's Strength, Mass and the other mass ability spells) takes its numbers from
the base spell's own row and applies them to the caster, one of its subjects;
the other subjects are listed under `omitted`.

Spell resistance and temporary hit points (abilities.py `SR_MOD`, `TEMP_HP`,
`DRAIN_TEMP_HP`): a spell that grants spell resistance (Spell Resistance and
its mass version) is an `sr` modifier, and the highest spell resistance a
creature has applies. Spell Vulnerability is a negative `sr` modifier on the
target. A melee touch spell that allows spell resistance (Shocking Grasp,
Combust, Vampiric Touch) rolls the caster level check after the touch hits.
Temporary hit points (False Life, Aid, Mass, Righteous Fury) are a `temp_hp`
pool: damage comes off the pool first, and two pools do not add (the larger
one holds). Vampiric Touch gives the caster a pool equal to the damage its
touch dealt (temporary hit points the target lost count), at most the
target's hit points and temporary hit points + 10, for 1 hour. Try it:

    python fight.py codex-spell-shocking-grasp vs codex-spell-spell-resistance --seed 1
    python fight.py codex-spell-vampiric-touch vs owlbear --seed 1

Still gaps: spell resistance against one alignment's spells only (the Mantle
of Chaos, Evil, Good and Law), a bonus on the caster level check against
spell resistance (True Casting, Assay Spell Resistance), and spells whose
several effects share one spell resistance roll.

<!-- generated: python scripts/importers/codex_dnd35_spell.py --markdown -->
| Family | Rows | Converted | Gap |
|---|---:|---:|---:|
| spell | 1753 | 185 | 1568 |
| epic_spell | 64 | 0 | 64 |

| Effect kind | Effects |
|---|---:|
| buff | 187 |
| summon | 32 |
| area | 10 |
| ray | 7 |
| energy single | 7 |
| energy cone | 6 |
| heal | 6 |
| energy burst | 6 |
| energy line | 5 |
| debuff | 5 |
| ability_damage | 4 |
| melee touch | 3 |
| cancel | 1 |
| ability_heal | 1 |
| dot | 1 |

| Gap | Rows |
|---|---:|
| no combat effect: utility | 104 |
| no combat effect: divination | 59 |
| needs primitive: compulsion | 49 |
| needs primitive: wall (persistent area of effect) | 49 |
| needs primitive: damage form outside the energy vocabulary | 43 |
| needs primitive: teleport | 37 |
| needs primitive: dispel magic | 34 |
| needs primitive: death effect | 26 |
| needs primitive: blinded condition | 25 |
| needs primitive: polymorph | 24 |
| needs primitive: illusion | 21 |
| needs primitive: creature-type restriction | 19 |
| needs primitive: triggered magic trap (glyph, symbol, sigil or snare) | 18 |
| needs primitive: one save or SR roll for several effects | 17 |
| needs primitive: damage reduction | 16 |
| needs primitive: fear conditions | 16 |
| needs primitive: healing another creature | 15 |
| no combat effect: skill or ability check modifier | 15 |
| needs primitive: negative energy damage (heals undead) | 13 |
| needs primitive: conjured force effect attacking separately | 12 |
| needs primitive: poison and disease | 12 |
| needs primitive: paralyzed condition | 12 |
| source: casting time missing | 12 |
| needs primitive: granted natural attack for a duration | 11 |
| needs primitive: Hit Dice comparison | 10 |
<!-- end generated -->
