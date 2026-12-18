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
(`ce-large-giant-cx`): the creature's own name is not in the row. A row that
was read by hand from the printed page (below) fights under the name the page
prints: the MM1 row the Codex called `(Fire, Extraplanar)` is
`fire-elemental-large-cx`, the MM2 row `Humanoid` is `boggle-cx`.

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

Hit Dice are every dice group before the hit point total: `3d8+9 plus 6d8+18
(67 hp)` (racial dice plus class levels) is 9 HD, `6d8+6d8+72` is 12. A 3.0
block with class dice and no printed base attack is refused, because the type
table gives the base attack of racial Hit Dice only.

The Epic Level Handbook and Deities and Demigods print an AC line of the form `AC: 20 (-1 size, +2
Dex, +6 natural, +3 deflection)` with no touch or flat-footed value. Touch AC
is then the total less the armor, shield and natural armor components, read
only when every component is signed and they add up to the total; the card
says the touch AC was worked out. A touch AC below 0 (Colossal, low Dexterity)
is still the gap `needs primitive: negative touch AC`.

Damage printed as `1d6 vile` (Book of Vile Darkness) or `1d4 corruption` (a
ghost's corrupting touch) is ordinary hit point damage; the card lists what the
word would add. `longbow (+4 Str bonus) +11/+6 ranged` is one attack entry.

## Damaged rows: clean scans and hand readings

Many rows carry damaged text: the scan lost a label column, two or three
creatures printed side by side were interleaved, a digit was misread. The
private repair store (`private/source-repairs/codex_dnd35_creature.json`,
`scripts/importers/_source_repair.py`) holds a clean copy of such a row's stat
block. It is book text and is never committed; a card parsed from it records
the sha256 of the clean copy and where it came from, next to the sha256 of the
row's own text. A store entry applies only while the row's text still hashes
to the value it was made for.

* `repair --export PATH` finds a clean scan of the same block in the OCR text
  under `I:/Sourcebooks` (same name, Hit Dice and hit points, AC total). It is
  used only when the row's own text fails on a source defect.
* A hand correction (source text beginning `hand correction`) is a reading of
  the printed page, checked against the PDF. It replaces the row's text
  whenever it was made for that text. It may also carry:
  * `creature`: the name the page prints, for a row the Codex named by a stray
    line. The card and the fighter take that name;
  * `confirmed`: plausibility guards the reader answered from the page
    (`bab`: a printed base attack above the Hit Dice; `saves`: a save above
    the usual ceiling). The printed value is kept, the card says so, and the
    receipt lists the guard. MM5's slinger scorpion (1 HD, printed with the
    base attack of the construct that launches it) is the one use so far;
  * `base_attack`: the base attack the reader worked out from the page for a
    3.0 block that prints none and whose Hit Dice are class levels, which the
    type table does not cover. The card says the value was stated by the
    reading and the receipt carries it. MM2's seven sample half-golems are
    the use so far: 1st-level fighters (Hit Dice and attacks "same as
    character", battleaxe bonus = +1 base, Strength, Weapon Focus), so +1
    where a 1 HD construct would get +0. A block that prints its own base
    attack refuses a stated one;
  * `row`, on an entry keyed by its own `<family>|<book>|<name>`: another
    creature printed in the same table as that row, for which the Codex has
    no row (MM2 prints the Gray Linnorm beside the Dread Linnorm, the
    Allosaurus beside the Ankylosaurus). It becomes a card of its own, tied to
    the row by the row's sha256 and marked `"row"` in `rules.json`. One whose
    name the Codex or the D35E import already has is left to them.
* When a hand reading is clean but the engine cannot run it, the gap is what
  stops the clean reading (`needs primitive: 0-ft reach`), not what the damage
  hid.
* `data/codex_dnd35_creature/hand_gaps.json` records the reader's verdict for a
  row that no reading can convert: what the page lacks (a value hidden at the
  binding, a book misprint that needs an owner ruling, a block with no attack)
  or the engine primitive it needs. The entry is keyed to the row's sha256.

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
With `NATIVE_REQUIRED=1` and cargo on PATH it runs every rule of 75 converted
creatures, spread across effect kinds (melee and full attacks, riders,
threat ranges, multipliers, ranged profiles, breath cones, resistance, SR),
against the control hobgoblin on the Python reference and the Rust kernel
with the same dice tape and requires identical results.

## Counts (export of 5 December 2026, tables of 17 December 2026)

| Family | Rows | Through D35E | Converted here | Not converted |
|---|---:|---:|---:|---:|
| creature | 1,499 | 291 | 1,081 | 127 |
| epic_monster | 64 | 33 | 17 | 14 |

`scripts/harvest/corpus_coverage.py` counts 1,098 rows as
`codex_dnd35_creature_converted`. The table holds 1,122 cards: 1,099 rows
(one shares its family, book and name with a row that does not convert, so
that Codex identity is not claimed) and 23 creatures printed in a row's table
with no row of their own. 294 cards were parsed from a clean copy, 278 of
them a hand reading of the page. By book: MM2 170, MM3 152, Fiend Folio 143,
Monsters of the Planes 107, MM4 103, MM5 93, MM1 77, Libris Mortis 74, Book of
Exalted Deeds 35, Lords of Madness 34, Draconomicon 33, Epic Level Handbook 33,
FC2 28, Book of Vile Darkness 23, FC1 10, Deities and Demigods 7.

## Gaps

The 140 rows that do not convert, by reason (`gaps.json`); 86 of them carry a
reader's verdict from the printed page (`hand_gaps.json`):

| Reason | Rows |
|---|---:|
| needs primitive: 0-ft reach (entering a foe's square; swarms and Tiny creatures) | 34 |
| source damaged: a value cannot be read in the only scan on the machine (mostly the Epic Level Handbook, hidden at the binding) | 19 |
| source: no attack, no damaging attack, no stat block of its own, or only the label column of a table | 18 |
| needs primitive: natural attack that deals ability damage and no hit point damage | 11 |
| needs primitive: creature template applied to a base creature | 10 |
| needs primitive: swarm attack or swarm damage (no attack roll) | 9 |
| needs primitive: attack damage type necrotic, psychic or poison | 10 |
| source: book misprint, short-form sample dragon or deity block (needs an owner ruling) | 8 |
| needs primitive: negative touch AC | 5 |
| needs primitive: attach, flat attack damage | 6 |
| other engine primitives, one row each | 10 |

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
