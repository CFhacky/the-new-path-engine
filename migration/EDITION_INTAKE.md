# Later-edition intake from harvested rows

On 7 December 2026 every real stat block that the reference layer already indexes for a later edition went through the ordinary compiler. Each index row is read by a committed layout under `examples/characters/editions`, and `scripts/conversion.py` reports each row field by field. The row keeps its book and page; no book text is copied. Run `python -m unittest discover -s tests -p test_edition_intake.py`.

| Edition | Index | Rows | Ready | Fields the layout reads | Fields reported unsupported |
|---|---|---:|---:|---|---|
| D&D 5e | `reference/dnd5e_creature_index.json` | 517 | 0 | name, six ability scores, HP, AC | alignment, CR, size, speed, type, book, page and span |
| GURPS 4e | `reference/gurps_creature_index.json` | 472 | 0 | name, ST, DX, IQ, HT, Will, Per, HP, DR, Dodge, Parry | FP, Move, SM, Speed, creature type, origin, book, page and span |
| AD&D 2e | `reference/ad2e_monster_index.json` | 96 | 0 | name, THAC0, Hit Dice | armour class (a descending value with its base in one string), attacks, damage, special attacks and defenses, magic resistance, movement, morale and the ecology fields |

No row is ready, and none can be from the index alone. The indexes carry no executable attacks, and a fused d20 layer (HP, AC, DR, initiative, BAB, saves and a main action) needs a reviewed overlay, which is an owner decision. The foreign HP, AC, DR, Dodge and Parry stay source evidence, and the GURPS attributes give candidate d20 ranges only. Rows where the harvest left a mapped value empty are listed with one review note per field: 94 5e rows have no ability scores and 3 have no HP. In GURPS, 317 rows have no Parry, 188 no DR, 47 no HP and 21 no Dodge.

With a labelled test-only fused overlay, the first row of each edition compiles ready and takes a first roster turn against the MM1 hobgoblin, so the path itself runs. Those values are not a conversion.

No Pathfinder 1e or 2e, D&D 4e or 2024 5e rows exist in the reference indexes. On 8 December 2026 one open-content Pathfinder 1e stat block and one 5e SRD 5.1 API export were added as single inputs under `examples/characters/editions` and run through `tests/test_native_translation.py`. The other edition indexes (GURPS 3e creatures, Warhammer adversaries) carry systems the compiler does not declare.
