# Codex converter: WFRP creatures and Warhammer wargame units

`scripts/importers/codex_warhammer_other.py` makes three Codex families
fightable:

| Family | Rows | Converted | Fighter names |
|---|---:|---:|---|
| wfrp_creature (WFRP 2e Bestiary, Tome of Corruption, Armoury, Renegade Crowns, Thousand Thrones) | 265 | 237 | `<slug>-wfrp` |
| whfb_wargame (WHFB 8th edition army books) | 302 | 248 | `<slug>-whfb` |
| wh40k_wargame (40K codexes, 2nd and 5th edition) | 136 | 101 | `<slug>-wh40k` |

Before this converter all 703 rows were `needs_adapter` / `missing_full_text`.
`corpus_coverage.py` reports 589 rows converted (237 + 251 + 101): a WHFB name
that appears twice in one book shares the first row's status there, while the
table above counts each row.

```
python fight.py --list                         # the Warhammer names are listed last
python fight.py bloodthirster-whfb vs space-marine-wh40k
python fight.py dragon-wfrp owlbear
python fight.py spectre-wfrp hobgoblin
python fight.py lord-dante-wh40k arik
python fight.py ghoul-wfrp dire-rat --count 20
python scripts/importers/codex_warhammer_other.py --markdown   # counts and gaps
```

## How a row becomes a card

Stat blocks are parsed deterministically
(`codex_warhammer_other_lib/statblock.py`):

* **WFRP 2e**: the export's structured WS, BS, S, T, Ag, WP, A, W, SB, M fields
  (A/W/SB/M from the stat block's Secondary Profile table when the fields are
  missing), the stat block's `Weapons:` line (else the weapons field), talents,
  and body Armour Points from the `Armour Points:` / `Armour (...)` line, else
  the armour class, plus Scales (n). Weapon damage comes from the vendored WFRP
  2e weapon table (`vendor/wfrp2e-foundry`, via `other_editions.wfrp2e()`);
  natural attacks with Natural Weapons are hand weapons (SB), as the talent
  says. A weapon's own stated damage (`1d10+4`) or WS (`WS 71`) wins.
  Strike Mighty Blow adds +1 melee damage. A > 1 becomes a full-round attack
  with A swings at full bonus (WFRP's swift attack).
* **Wargame profiles** (M WS BS S T W I A Ld Sv): each value x10 is read as
  a WFRP percentile characteristic (I as Ag, Ld as WP), then the WFRP fixture
  applies. Wounds = W x (2T + 5), so a W1 T3 human has the WFRP 2e human
  average of 11. Armour save n+ is AC +2 x (7 - n), as is Scaly Skin (n+) or a
  stated natural armour save. Every model fights with a hand weapon at its S
  (WHFB gives every model one; 40K profiles list no wargear). WHFB Frenzy is
  +1 Attack; Flaming Attacks is fire damage. Second-edition rows whose column
  labels were lost (`c1 .. c9`) are read as M WS BS S T W I A Ld only when
  there are exactly nine columns (or ten with Ld 10 split). Every other
  special rule the row lists (the WHFB `SPECIAL RULES:` line, or the rule
  list a 40K entry opens with) is named on the card under omitted as
  `special rule <name>: not modelled`, never dropped silently.

### The labelled fixtures

No Warhammer-to-3.5 conversion is an owner ruling. The fixtures follow the
campaign's system-translator rates (Wounds x4-6 HP, so x5; the percentile to
3.5 score table) and are printed on every card and in every fight:

| Value | FIXTURE_WFRP |
|---|---|
| ability score | 10 + (characteristic - 30) / 5, floored (30 -> 10, 50 -> 14, 70 -> 18, 80 -> 20) |
| HP | Wounds x 5 |
| BAB | (WS - 25) // 5, minimum 0; ranged (BS - 25) // 5 |
| attack | BAB + Str modifier (ranged: + Dex modifier) |
| damage dice | weapon modifier against SB: -3 1d4, -2 1d4, -1 1d6, 0 1d8, +1 1d10, +2 1d12, +3 2d8; Impact two steps up; fixed-damage missiles (Bow 3) use damage - 3 |
| damage bonus | Str modifier (x1.5 two-handed); none for fixed-damage missiles |
| AC / touch | 10 + Dex (Ag) + round(1.6 x body AP) / 10 + Dex |
| hybrid parry | 3 + (10 + (WS - 30) // 5) // 2 |
| saves | HD = max(1, BAB); each save HD // 3 + Con (T), Dex (Ag), Wis (WP) |
| test DC | Average test 15, 2 per 10% (Challenging -10% = 17) |
| speed | M x 7.5 ft to the nearest 5 |

Toughness Bonus soak is folded into HP and Fort (DR 0), and noted on each card.

## Prose rules

`data/codex_warhammer_other/prose.json` holds 34 hand translations of rows'
special rules, each pinned to the sha256 of the row's full text. Only what the
text states is translated, into directives the converter compiles with the
fixture: a stated attack (Spectre's Chilling Touch, a Damage 4 attack that
ignores armour, is a touch attack), Impact on natural weapons (Dragon,
Hydra, Treemen, Shaggoth), stated natural armour (Giant Spider, Treemen),
immunity (Dragon Ogres to electricity), a poison rider (Ghoul, Silken: a Fort
save against the test DC), and WHFB Hexwraiths' fire attacks that allow no
armour save (touch). Everything else stated in the text is recorded as a gap.
A translation whose pin no longer matches the export is dropped at the next
build and flagged `stale_translation`.

## Privacy

The Codex text is private and is never committed. `rules.json` holds only the
compiled cards (numbers, weapon and rule names), the fighter name, the gap tag
and two receipts per row: the sha256 of its full text and of its structured
profile. Weapon names longer or odder than a name are written as
`(unparsed entry)`. Rebuild and check against the export with

```
python scripts/importers/codex_warhammer_other.py --build --export I:/repos/New-Path_Engine/private/codex-build/engine_data.json
python scripts/importers/codex_warhammer_other.py --check --export ...
```

Without the export everything (fight.py, corpus_coverage.py, the tests) runs
from the committed table.

## Gaps

Rows not converted (117):

| Gap | Rows |
|---|---:|
| needs primitive: vehicle armour facings (no T or W) | 29 |
| source: no weapons listed (animals and spirits with no attack) | 15 |
| needs primitive: random or variable T (crew and mounts that share a model's T) | 15 |
| source: profile without A / W / T / S / WS (OCR loss) | 28 |
| needs primitive: random or variable WS / A / W | 11 |
| source: unlabelled profile columns | 6 |
| source: no Attacks characteristic / no Wounds | 9 |
| weapon not in the WFRP 2e weapon table | 4 |

Features left out of converted cards (most common): Night Vision 81, Fear and
Terror effects (Frightening 53, Fear 31, Terror 18, Terrifying 15), Strike to
Injure 42, spellcasting 41, Always Strikes First 37, Strike to Stun 35, flight
(Fly 27, Flier 22), Undead 27 and Undead traits 18, Daemonic Aura 25, daemonic
and other ward saves (24 + 13), Will of Iron 22, Disarm 19, Frenzy (WFRP) 14,
Lightning Parry 13, Armour Piercing 8, Poisoned Attacks 7, Hatred 7.

## Sheet opt-in (PR #225)

PR #225 adds `SHEET_KEYS` to `scripts/importers/__init__.py`. These rows are
whole fighters, not sheet abilities, so no key is needed; fight.py reaches
them through `codex_warhammer_other.fight_sheet(name)` next to the D35E
lookup. If a sheet should borrow a card's attack, the one entry would be

```
"warhammer": (_warhammer, set(), False),   # _warhammer(name, params, raw) ->
# ({label: rule}, receipt, None) from codex_warhammer_other.creature_names()[name]
```
