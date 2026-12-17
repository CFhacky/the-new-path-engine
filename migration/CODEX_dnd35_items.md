# Codex D&D 3.5 magic items (magic_item, epic_item)

`scripts/importers/codex_dnd35_items.py` turns 3.5 magic items from the Codex
export into engine rules. Each converted item is checked by
`abilities.py`. The table at
`scripts/importers/data/codex_dnd35_items/rules.json` holds the rules and a
sha256 of each row's full text. It does not hold the text itself.

## What converts

- **Weapons** (`weapon`): "+N <properties> <base weapon>" rows become a
  profile on the SRD base weapon. Attack and damage come from the wielder,
  plus the item's enhancement. Keen doubles the threat range. Flaming, frost,
  shock and corrosive add a 1d6 energy rider. Ranged weapons keep their range
  increment as their maximum range. Large and Small weapons scale their dice.
- **Weapon properties** (`property`): the special ability on its own. It
  takes the wielder's weapon (dice, critical, ranged) as parameters, so it
  goes on any weapon.
- **Worn static bonuses** (`worn`): deflection, natural armor, armor bonus,
  insight and luck AC, saves and attack bonuses. These apply at the start of
  the encounter. Rows priced "+1 to +N" take a `bonus` parameter that is
  checked against the range.
- **Charged or activated powers** (`activated`): N/day or charge powers
  become manual abilities that pay from a named pool (`cx_<item>`, with max
  and reset). Examples are Flame Tongue's ray, Gloves of Flame and Ring of
  Avoidance.
- **Staffs** (`staff`): every listed spell that the D35E or PRC8 spell
  converters already compile is cast at the staff's caster level. It uses
  that level's DC and pays from a 50-charge pool.

- **Spell resistance and temporary hit points**: a worn item that grants
  spell resistance (Mantle of Spell Resistance, SR 21) is an `sr` modifier
  from the start of the encounter; a creature's highest spell resistance
  applies. A Shattermantle weapon lowers the struck creature's spell
  resistance by 2 for a round, and repeated hits add up. Items that give
  temporary hit points (Amulet of Tears, Heartening armor, Elixir of
  Adamantine Blood) create a `temp_hp` pool that damage comes off first; two
  pools do not add. Try
  `python scripts/importers/codex_dnd35_items.py fight hobgoblin --item "Amulet Of Tears" vs owlbear --seed 3`.

Each item's receipt lists the parts the engine cannot run yet. Examples are
bane, holy and unholy, conditions inflicted on a critical hit, materials, and attacks of
opportunity from staff casting. These parts are left out and are never
approximated. Rows that `other_editions` already converts (Cloak of
Resistance, Protection, Vest of the Archmagi and others) stay with it:
`codex_converted` returns False for them.

## Run it

Fight with an item equipped on any control sheet or D35E creature:

    python scripts/importers/codex_dnd35_items.py fight hobgoblin --item "Flame Tongue" vs owlbear --seed 3
    python scripts/importers/codex_dnd35_items.py fight evoker --item "Gauntlets Of The Blazing Arc" --item "Ring Of Avoidance" vs hobgoblin --count 5
    python scripts/importers/codex_dnd35_items.py fight hobgoblin --item "Energy Aura" vs dire-rat

`--item` applies to the fighter named just before it. It can be repeated.
The fight runs on the Rust kernel when one is built, and on the Python
reference otherwise. If a charged power cannot resolve (for example a ray
against a creature with no Dodge rating), the wielder uses its weapon.

Other commands:

    python scripts/importers/codex_dnd35_items.py --list            # every converted item and its kind
    python scripts/importers/codex_dnd35_items.py --verify PATH     # receipts against a local export
    python scripts/importers/codex_dnd35_items.py                   # the report below

In code, `compile_item(name, book=None, **params)` returns the rules and a
receipt, and `equip(card, name, book)` adds the item to a card. The sheet key
is `codex_item`. Once the shared sheet-key hook is on main, register it in
`SHEET_KEYS`:

    "codex_item": (lambda name, params, raw: codex_dnd35_items.sheet_entry(name, params, raw),
                   {"book", "family"}, True)

## Rebuilding

The table is built from the private export:

    python -m scripts.importers.codex_dnd35_items_lib.build --export PATH

Hand translations are in `codex_dnd35_items_lib/specs.py`. The parsers are in
`parse.py` and `weapons.py`. Gap tags that start with "needs primitive" or
"needs converter" were reviewed. "source: no combat effect found (keyword
triage)" means only a keyword scan read the row. Many of those rows are
utility items with no combat effect, but they have not been read one by one.

Rows read one by one from their full text (the corpus translator's convert
pass) are in `specs.BATCH1` to `specs.BATCH5`. A verdict there that starts
"no combat effect" or "source: no combat rule in the text" says the text
states no fight effect, and `scripts/importers/noncombat.py` records the row. Every other verdict
names what the engine lacks. Staff spell lists the Codex scan misreads are
corrected (`ocr`) against the alternate DMG scan in I:/Sourcebooks; only
spell names, charges and caster levels are committed. Epic rows the Codex
scan garbles were read in the alternate ELH scan; where both are unreadable
the row stays blocked with a source gap. Weapon properties may add a flat
amount to every hit (`damage`, Collision) or set profile fields (`profile`,
Precise's shooting into melee without the -4).

## Tests

`tests/test_codex_dnd35_items.py` runs without the export. It checks that
every converted row validates, that the table holds no text, and that
specific item numbers are correct. It also checks kernel parity: every
converted row is equipped on the control hobgoblin, and its first turn must
be identical on the Python reference and the Rust kernel. With
`NATIVE_REQUIRED=1`, the parity test must run.

<!-- generated: python scripts/importers/codex_dnd35_items.py -->
| Family | Distinct rows | Converted here | Kept by other_editions | Gap named |
|---|---:|---:|---:|---:|
| magic_item | 1449 | 472 | 74 | 903 |
| epic_item | 130 | 10 | 12 | 108 |

| Rule kind | Rows |
|---|---:|
| weapon | 219 |
| worn | 102 |
| activated | 84 |
| property | 32 |
| spell | 27 |
| metamagic | 18 |
| staff | 17 |

| Gap | Rows |
|---|---:|
| source: no combat effect found (keyword triage) | 143 |
| needs review: burst or critical-hit wording (keyword triage) | 37 |
| needs primitive: damage reduction modifier | 33 |
| needs primitive: summoned creature | 30 |
| needs primitive: condition on the target | 23 |
| needs primitive: damage to a creature that strikes the wearer | 18 |
| source: full text unreadable (OCR) | 17 |
| needs review: line wording (keyword triage) | 14 |
| no combat effect: utility | 10 |
| needs primitive: modifier limited by target type or alignment | 8 |
| needs primitive: energy immunity modifier | 7 |
| needs primitive: extra spell slots granted by an item | 5 |
| needs feature: turn or rebuke undead | 5 |
| needs primitive: wall (persistent area of effect) | 5 |
| needs primitive: caster level modifier | 5 |
| needs primitive: essentia investment | 5 |
| source: the Codex scan and the alternate ELH scans garble the row | 4 |
| no combat effect: divination | 4 |
| no combat effect: a vehicle's movement | 4 |
| source: staff caster level unreadable | 4 |
| spell Dimension Door: needs primitive: teleportation | 4 |
| needs primitive: negative levels (an unskilled holder); spell effects once per day | 4 |
| needs primitive: suppressing a magic item's functions | 3 |
| spell Spell Turning: needs primitive: spell turning | 3 |
| needs primitive: uncontrolled summoned creatures | 3 |
<!-- end generated -->
