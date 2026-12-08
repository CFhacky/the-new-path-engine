# Codex converter: GURPS 3e (creatures, items, spells)

`scripts/importers/codex_gurps3e.py` turns the Codex's GURPS 3e rows into fights
and rules the Rust kernel runs. It is a plug-in under `scripts/importers/`, so
`corpus_coverage.py` and `codex_bindings.py` pick it up with no other edit.

## What you can run

Every converted 3e creature is a fighter named `<slug>-g3`:

    python fight.py arik wolf-g3
    python fight.py hobgoblin vs wolf-g3 wolf-g3 --count 5
    python fight.py hobgoblin vs sabertooth-smilodon-g3 --count 4
    python fight.py arik tyrannosaurus-g3
    python fight.py retsu vs bear-kodiak-g3
    python fight.py rilvyr vs lion-g3 bear-kodiak-g3 --count 3
    python fight.py --list          # the GURPS 3e line lists all 632 names

When two books use the same creature name, the later book's card has a tag:
`-b-g3` (Bestiary), `-fb-g3` (Fantasy Bestiary), `-sb-g3` (Space Bestiary), or
`-dino-g3` (Dinosaurs), for example `aurochs-dino-g3`.

Spells and magic items compile from code:

    from importers import codex_gurps3e as g3
    g3.compile_spell("Fireball", skill=14, energy=3)        # 3d burning missile
    g3.compile_spell("Major Healing", skill=13, energy=4)   # heals 8
    g3.compile_spell("Shield", skill=12, level=3)           # +3 defense, 6 fatigue
    g3.compile_item("Smiter", st=12)                        # base weapon + Puissance/Accuracy
    g3.compile_item("Sun Staff")                            # casts Fireball at skill 16

## Counts

| Codex family | Rows with text | Converted |
|---|---:|---:|
| gurps3e_creature | 853 | 632 |
| gurps3e_item | 752 | 32 |
| gurps3e_spell | 766 | 16 |

Run `python scripts/importers/codex_gurps3e.py --markdown` for the full gap
table. The largest gaps:

| Gap | Rows |
|---|---:|
| source: no combat rule in the text (utility or plot item) | 681 |
| needs primitive: quick contest against the subject's attribute (resisted spell) | 194 |
| source: no combat rule in the text (utility spell) | 139 |
| needs primitive: persistent area of effect | 96 |
| source: damage not legible in the stat block (OCR) | 79 |
| source: information spell (no combat effect) | 51 |
| needs primitive: enchantment (item creation) | 49 |
| source: dodge not legible in the stat block (OCR) | 40 |
| needs primitive: multi-second casting (various durations) | 140+ |

## How rows are converted

- **Creatures.** `codex_gurps3e_lib/statblock.py` reads ST, DX, IQ, HT, HP,
  Move, Dodge, PD, DR, Reach and the attack damage from the stat block. It
  tolerates the OCR damage that is common in these books: `1d` read as `l`,
  `I` or `]`; `IQ` read as `1Q`; `HT` read as `BT`; a lost slash in `PD/DR`
  (it accepts a split only when exactly one is plausible). When the block has
  no damage, it falls back to damage written in the description. Any value it
  cannot read makes the row a named gap; it never guesses. The card uses the
  same hybrid GURPS shape as `gcs_gurps`:
  - `accuracy` is `martial_band(DX)`
  - `defense` and `dodge` are Dodge + PD
  - `dr` is DR
  - `hp` is HP, or HT when the block lists no separate HP
  - attacks are the parsed dice
- **Spells.** `codex_gurps3e_lib/translate.py` translates 16 combat spells
  into the `abilities.py` vocabulary.
  - Touch spells: Shocking Touch and Burning Touch.
  - Jets: Steam Jet, Acid Jet and Flame Jet.
  - Missile spells: Fireball, Lightning, Acid Ball, Sunbolt, Stone Missile,
    Ice Sphere and Ice Dagger.
  - Healing: Minor Healing and Major Healing.
  - Defense: Shield and Reflexes.

  Damage and healing scale with the energy spent, and fatigue equals the
  energy cost. Every other spell is classified into a named gap: resisted,
  area, enchantment, information, blocking, multi-second casting, or utility.
- **Items.** 31 magic weapons map to a GURPS Basic Set weapon (resolved
  through GCS with `strict_book`). Accuracy adds to skill and Puissance adds
  to damage, and Might adds ST. The Sun Staff casts Fireball. Other items get
  a named gap.

## Committed data and receipts

`scripts/importers/data/codex_gurps3e/creatures.json` and `rules.json` contain
numbers, gap tags and translation keys only. Each row carries the sha256 of the
row's full Codex text as its receipt. No source prose is committed.

Rebuild or check the tables against a local export:

    python scripts/importers/codex_gurps3e.py --build  ../private/codex-build/engine_data.json
    python scripts/importers/codex_gurps3e.py --verify ../private/codex-build/engine_data.json

`--verify` reports every row whose text hash or parsed numbers have drifted.

## Tests

`tests/test_codex_gurps3e.py` passes without the export. Two receipt tests are
skipped when the export is missing; set `CODEX_EXPORT` to the export path to run
them. With `NATIVE_REQUIRED=1` and cargo on PATH, the parity tests compare the
Python reference and the Rust kernel on recorded dice:
- every spell and item row, on seeds 0 to 2 (more than 45 rows)
- every third creature card, attacking a hobgoblin (more than 200 turns)

## Pending shared edit (sheet keys)

PR #225 (`SHEET_KEYS` in `scripts/importers/__init__.py`) is still open, so this
converter does not edit that file. Once #225 merges, add these entries so that
character sheets can name 3e spells and items directly:

    def _g3(kind):
        def run(name, params, raw):
            from . import codex_gurps3e
            rules, receipt = getattr(codex_gurps3e, "compile_" + kind)(name, **params)
            return rules, receipt, None
        return run

    SHEET_KEYS["gurps3e_spell"] = (_g3("spell"), set(), False)
    SHEET_KEYS["gurps3e_item"] = (_g3("item"), set(), False)
