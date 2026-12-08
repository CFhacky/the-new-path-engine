# Later-edition intake from harvested rows

On 7 December 2026 every real stat block that the reference layer already indexes for a later edition went through the ordinary compiler. Each index row is read by a committed layout under `examples/characters/editions`, and `scripts/conversion.py` reports each row field by field. The row keeps its book and page; no book text is copied. Run `python -m unittest discover -s tests -p test_edition_intake.py`.

| Edition | Index | Rows | Ready | Fields the layout reads | Fields reported unsupported |
|---|---|---:|---:|---|---|
| D&D 5e | `reference/dnd5e_creature_index.json` | 517 | 0 | name, six ability scores, HP, AC | alignment, CR, size, speed, type, book, page and span |
| GURPS 4e | `reference/gurps_creature_index.json` | 472 | 0 | name, ST, DX, IQ, HT, Will, Per, HP, DR, Dodge, Parry | FP, Move, SM, Speed, creature type, origin, book, page and span |
| AD&D 2e | `reference/ad2e_monster_index.json` | 96 | 0 | name, THAC0, Hit Dice | armour class (a descending value with its base in one string), attacks, damage, special attacks and defenses, magic resistance, movement, morale and the ecology fields |
| D&D 4e | `reference/dnd4e_creature_index.json` | 64 | 0 | name, six ability scores, HP, AC, and level, the three non-AC defenses, initiative and first melee attack bonuses as parameters | book, page, span, role, type, XP, bloodied, melee power name, reach, defense and dice |

No row is ready, and none can be from the index alone. The indexes carry no executable attacks, and a fused d20 layer (HP, AC, DR, initiative, BAB, saves and a main action) needs a reviewed overlay, which is an owner decision. The foreign HP, AC, DR, Dodge and Parry stay source evidence, and the GURPS attributes give candidate d20 ranges only. Rows where the harvest left a mapped value empty are listed with one review note per field: 94 5e rows have no ability scores and 3 have no HP. In GURPS, 317 rows have no Parry, 188 no DR, 47 no HP and 21 no Dodge.

With a labelled test-only fused overlay, the first row of each edition compiles ready and takes a first roster turn against the MM1 hobgoblin, so the path itself runs. Those values are not a conversion.

No Pathfinder 1e or 2e, D&D 4e or 2024 5e rows exist in the reference indexes. On 8 December 2026 one open-content Pathfinder 1e stat block and one 5e SRD 5.1 API export were added as single inputs under `examples/characters/editions` and run through `tests/test_native_translation.py`. The other edition indexes (GURPS 3e creatures, Warhammer adversaries) carry systems the compiler does not declare.

## Single open-content inputs (8 December 2026)

| Edition | Input | Licence | Overlay basis |
|---|---|---|---|
| Pathfinder 1e | `pf1-hobgoblin.json`, Bestiary hobgoblin transcribed from d20pfsrd | Open Game Content | 3.5 chassis totals carried unchanged |
| D&D 5e | `srd51-hobgoblin.json`, the 5e SRD API export | SRD 5.1, CC-BY-4.0 | Rebuilt with 3.5 rules from scores and armour |
| Pathfinder 2e | `pf2-hobgoblin-soldier.json`, the Foundry pf2e pack file at commit cf9c2a29 | ORC content; Apache-2.0 code | Rebuilt with 3.5 rules from modifiers and gear |

Each one runs input to first kernel turn in `tests/test_native_translation.py`. No overlay is an owner ruling.

Blocked on source: AD&D 2e. D&D 4e has no open-licensed source either, but on 8 December 2026 its private page-order text gave a structured index (see below). On 8 December 2026 GitHub code and repository searches for structured 2e and 4e monster data found nothing open-licensed. The 4e matches (a Foundry 4e compendium of WotC monsters) carry no licence, and 2e has no open game licence. Old-School Essentials packs (a B/X clone) also turned up, but their repositories carry no licence. The 96 indexed AD&D 2e rows above remain the 2e evidence. The kernel refused a Pathfinder 2e card that carried `edition_data` (`card key edition_data`), so the layout puts the PF2 modifiers in `parameters`.

## D&D 4e from the private text (8 December 2026)

`scripts/dnd4e_creature_harvest.py` reads the 4e books that exist locally as page-order text: the Neverwinter Campaign Setting and Dragon Magazine #364-#417 under `I:\Sourcebooks\_text`. It indexes 64 MM3-format stat blocks, from 149 lines in that text that carry four defenses. Blocks without a level line close above the defenses, or without an Alignment, Languages or Equipment line to end them, are skipped. Pre-2010 Monster Manual-format blocks in the early issues are not parsed. Each row keeps names and numbers only, with the book, PDF page, line span and a sha256 of the block's source lines. Each source keeps its file sha256. No book text is committed.

The Kobold Dragonshield (Dragon Magazine #385, PDF page 89) runs from its index row to a first kernel turn in `tests/test_edition_intake.py`. Its overlay separates out the 4e half-level bonus and rebuilds the rest with 3.5 rules. Mob Attack, Trap Sense, Shifty, Dragonshield Tactics, the mark and the resistances are listed unresolved. The overlay is not an owner ruling. On a machine with the private text, the test re-harvests it and checks the committed index, receipts included. Elsewhere that check is skipped.
