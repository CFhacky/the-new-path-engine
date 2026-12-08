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
descriptions or OCR text with no usable mechanics.

<!-- generated: python scripts/importers/codex_dnd35_spell.py --markdown -->
| Family | Rows | Converted | Gap |
|---|---:|---:|---:|
| spell | 1772 | 74 | 1698 |
| epic_spell | 64 | 0 | 64 |

| Effect kind | Effects |
|---|---:|
| buff | 85 |
| energy single | 7 |
| energy burst | 6 |
| energy cone | 5 |
| heal | 5 |
| ray | 5 |
| debuff | 3 |

| Gap | Rows |
|---|---:|
| no combat effect: utility | 183 |
| casting time longer than a round | 154 |
| no combat effect: divination | 88 |
| needs primitive: summoned creature card | 72 |
| source: casting time missing | 69 |
| no combat effect: skill or ability check modifier | 59 |
| needs primitive: compulsion | 53 |
| needs primitive: wall (persistent area of effect) | 47 |
| needs primitive: persistent area of effect | 46 |
| needs primitive: damage form outside the energy vocabulary | 46 |
| needs primitive: epic spell effect | 39 |
| needs primitive: ability damage | 36 |
| needs primitive: dispel magic | 35 |
| needs primitive: spell resistance grant | 31 |
| needs primitive: teleport | 30 |
| needs primitive: polymorph | 29 |
| needs primitive: blinded condition | 29 |
| needs primitive: death effect | 29 |
| needs primitive: ability score modifier | 25 |
| needs primitive: creature-type restriction | 24 |
| needs primitive: damage reduction | 22 |
| epic seed spell: needs primitive: epic spell development | 20 |
| needs primitive: fear conditions | 20 |
| needs primitive: damage on later rounds | 20 |
| needs primitive: illusion | 19 |
<!-- end generated -->
