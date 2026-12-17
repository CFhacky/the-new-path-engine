# Codex 3.5 creatures as fight cards (codex_dnd35_creature)

`scripts/importers/codex_dnd35_creature.py` turns the 3.5 Codex families
`creature` and `epic_monster` into fight cards that `fight.py` runs on the Rust
kernel. The rules text comes from the owner's private Codex export
(`private/codex-build/engine_data.json`). That text is never committed. The
repository holds only the parser's output: one fight card per converted row
plus the sha256 of the row's full text, in
`scripts/importers/data/codex_dnd35_creature/rules.json`, and one gap reason per
row that does not convert, in `gaps.json`.

## What runs

Each converted creature fights under its slug plus `-cx`:

    python fight.py arik storm-drake-cx
    python fight.py rilvyr beholder-cx --count 20
    python fight.py angel-of-decay-cx vs bone-devil-osyluth-cx
    python fight.py owlbear vs armanite-cx
    python fight.py rilvyr ancient-blue-dracolich-cx
    python fight.py --list            # every name, under "Codex 3.5 creatures"

When two rows share a slug, the book goes before `-cx`
(`demogorgon-prince-of-demons-fc1-cx`, `sylph-mm2-cx`); rows sharing a whole name are numbered (`...-fc2-2-cx`). Rows named by their alignment
line in MM4, MM5 and the Fiendish Codices keep that name
(`ce-large-giant-cx`): the creature's own name is not in the row.

A card has the printed hit points, AC, touch AC, initiative, base attack,
saves, ability scores, spell resistance, energy resistance and immunity, land
speed and reach. Its rules are:

* the first melee Attack entry, as a main action;
* the first melee Full Attack option, as a full-round action, with iteratives
  as offsets and "2 claws" as two swings, the printed damage dice and bonus,
  threat range and multiplier, energy damage types and energy riders
  ("plus 1d6 fire");
* the first ranged option, when it names a weapon in the SRD weapon table
  (D35E's weapon records): a ranged profile out to ten range increments, five
  for a thrown weapon. Range-increment penalties are not modelled;
* a cone breath weapon of energy damage with a Reflex save for half, read from
  its fixed phrase. A printed "once every 1d4 rounds" is the engine's rolled
  lock (`"recharge": {"rounds": "1d4"}`, after PRC8's breath lock): the die is
  rolled on use and the breath is ready again that many rounds later. Any other
  usage (fixed rounds, per day, none printed) is, as on the reviewed
  force-dragon sheet, used at most once per encounter.

3.5 creatures have no hybrid Parry or Dodge and no approved conversion
(`migration/GM_RULINGS_REQUIRED.md`). Like D35E creatures they fight with active
defense 0 (AC only), and the fight prints that with everything the card leaves
out (special attacks and qualities, DR, spells, movement modes, non-energy
riders, other attack options).

## The parser

`codex_dnd35_creature_lib/statblock.py` reads three printed layouts:

* the MM1-MM3, Fiend Folio, Libris Mortis, Draconomicon and ELH block
  (`Hit Dice:`, `Armor Class:`, `Full Attack:`), including the 3.0 books whose
  attack dice are in a separate `Damage:` field. A 3.0 block prints no base
  attack; it is derived from the Hit Dice and the type (3.0 MM table 1-1) and
  the card says so;
* the MM4, MM5 and Fiendish Codex block (`hp 60 (8 HD)`, `AC`, `Melee`,
  `Ranged`, `Base Atk`);
* the 5e-format blocks of "Monsters of the Planes (3pp)", converted by
  `fifth.py` with the 5e SRD import's idioms (3.5 BAB from the Hit Dice and
  type, accuracy BAB plus the ability modifier 5e used, good or poor saves,
  touch 10 + Dex, the fixed Multiattack sentence forms).

It reads only stat-block fields and the fixed breath-weapon phrase. Scanned
books misread digits, so a block is refused when its AC components do not sum
to its total, a save is far above 2 + HD/2 plus the best modifier, the base
attack exceeds the Hit Dice, or two stat columns are printed side by side. An
attack bonus far above base attack plus the best modifier drops that attack.

Rows that the D35E import already makes executable stay with it
(`d35e_import.codex_converted`): they are not in either table and
`codex_converted` returns false for them. The export has rows that share a
family, book and name but not their text. They are keyed `<key>#2`,
`<key>#3`, and the Codex identity counts as converted only when every row
under it converts.

## Rebuilding and checking

    python scripts/importers/codex_dnd35_creature.py build --export private/codex-build/engine_data.json
    python scripts/importers/codex_dnd35_creature.py verify --export private/codex-build/engine_data.json
    python scripts/importers/codex_dnd35_creature.py           # counts and gap reasons

`tests/test_codex_dnd35_creature.py` runs from the committed table: every rule
validates, the cards compile, nothing long enough to be rules text is
committed, D35E rows are not claimed, and synthetic stat blocks in both
layouts parse. With the export present (or `CODEX_EXPORT` set) it also checks
every committed sha256 and that every committed card is the parser's output.
With `NATIVE_REQUIRED=1` and cargo on PATH it runs every rule of 76 converted
creatures, spread across effect kinds (melee and full attacks, riders,
threat ranges, multipliers, ranged profiles, breath cones, resistance, SR),
against the control hobgoblin on the Python reference and the Rust kernel
with the same dice tape and requires identical results.

## Counts (export of 5 December 2026)

| Family | Rows | Converted before | Converted after |
|---|---:|---:|---:|
| creature | 1,499 | 291 (D35E) | 1,073 (291 D35E + 782 here) |
| epic_monster | 64 | 33 (D35E) | 33 (D35E) |

`scripts/corpus_coverage.py` counts 782 rows as `codex_dnd35_creature_converted`.
The table holds 784 converted rows: two more share their family, book and
name with a row that does not convert, so their Codex identity is not
claimed. By book: Fiend Folio 130,
Monsters of the Planes 102, MM4 99, MM5 92, Libris Mortis 67, MM3 65, MM2 62,
MM1 38, Lords of Madness 32, Draconomicon 31, FC2 27, Book of Exalted Deeds 19,
Book of Vile Darkness 12, FC1 8. All 31 remaining `epic_monster` rows are ELH
scans whose labels the OCR lost.

## Gaps

The 455 rows that do not convert, by reason (`gaps.json`):

| Reason | Rows |
|---|---:|
| source: stat-block labels unreadable (OCR or layout) | 127 |
| source: side-by-side variant columns | 66 |
| source: hit dice not in stat-block form (templates, scans) | 50 |
| source: ability scores not in stat-block form | 31 |
| needs primitive: 0-ft reach (entering a foe's square; mostly swarms) | 29 |
| source: initiative not in stat-block form | 24 |
| source: armor class not in stat-block form | 23 |
| source: saves not in stat-block form | 13 |
| source: attack without damage | 9 |
| source: AC components disagree with the total (OCR) | 7 |
| needs primitive: natural attack that deals ability damage and no hit point damage | 6 |
| swarm damage | 6 |
| needs primitive: attack damage type necrotic | 5 |
| needs primitive: immobile creature | 5 |
| other (24 reasons, 5 rows or fewer each) | 54 |

Inside converted cards the largest omissions are special attacks and
qualities (named, not modelled), DR (3.5 DR is bypassed by material or
alignment; the sheet's `dr` is hybrid armor DR), flight, swim, climb and
burrow speeds, and non-energy riders (poison, disease, ability damage,
improved grab). The engine primitives that would convert the most further
rows or features are 0-ft reach for swarms, swarm damage, ability damage,
and DR with a bypass. Line breath weapons convert (abilities LINE_AREA).

## Sheet opt-in

The rows here are whole creatures, so they are fighters rather than abilities
a character sheet carries. PR #225 (sheet opt-in through `SHEET_KEYS` in
`scripts/importers/__init__.py`) is not merged; when it is, the one entry this
converter would add is a key whose compile function returns a creature's
attack rules by fighter name, for example
`"codex_creature": (_codex_creature, set(), True)` with `_codex_creature`
returning `codex_dnd35_creature.card(codex_dnd35_creature.creature_names()[name])["abilities"]`.
