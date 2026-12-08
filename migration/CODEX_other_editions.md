# Codex rows from other editions: 5e and AD&D 2e

`scripts/importers/codex_other_editions.py` makes Codex rows from the owner's
5e and AD&D 2e books executable: 5e creatures, spells and magic items, and
AD&D 2e spells and psionic powers. The rules text stays private. The
repository holds only engine rules, parsed stat-block numbers, action names,
short notes on what each rule leaves out, and the sha256 of each row's full
text as its receipt.

## What you can run

Any converted 5e creature fights under `5e-<slug>` (or `<slug>-5ex` when an
SRD monster or another fighter already has that name):

    python fight.py 5e-merregon vs hobgoblin
    python fight.py 5e-asmodeus vs force-dragon --count 20
    python fight.py --list          # the 5e Codex creatures are listed last

The wrapper also lets a one-file control sheet (`evoker`, `hobgoblin`,
`dire-rat`) carry translated spells, items and powers, joined with `+`:

    python scripts/importers/codex_other_editions.py fight evoker+abyssal-burst vs hobgoblin
    python scripts/importers/codex_other_editions.py fight evoker+fel-explosion vs 5e-merregon
    python scripts/importers/codex_other_editions.py fight hobgoblin+hellforged-greatsword vs hobgoblin
    python scripts/importers/codex_other_editions.py fight evoker+displacement+ballistic-attack vs dire-rat
    python scripts/importers/codex_other_editions.py --rules     # every name you can carry

The carried rows go first in sheet order, so the automatic fighter uses them
first. A weapon takes the sheet's own first attack total and damage bonus;
spells and powers take the sample inputs (save DC 15, attack +7, level 10,
power score 12) and a "codex slot" pool of four casts. Each fight prints the
inputs used and what the rule leaves out.

## Counts

Measured with `python scripts/corpus_coverage.py --export ...` on the export
of 8 December 2026 (13:33).

| Family | Rows | Converted before | Converted after | Gaps |
|---|---:|---:|---:|---:|
| dnd5e_creature | 517 | 19 (dnd5e.py, SRD 5.1) | 400 (19 + 381) | 117 |
| dnd5e_item | 575 | 0 | 104 | 471 |
| dnd5e_spell | 102 | 0 | 15 | 87 |
| ad2e_psionic | 150 | 0 | 5 | 145 |
| ad2e_spell | 72 | 0 | 3 | 69 |
| dnd4e_creature | 64 (registry only) | 0 | 0 | 64 |

The 4e rows have no rules text in the Codex (index only); each is recorded
with that reason. Two Lemure rows share one book and name; both count once
each, through the first row's stat block.

Converted spells: Abyssal Blast, Abyssal Burst, Abyssal Eruption, Abyssal
Howl, Abyssal Spines, Blightfire, Call the Stars, Fel Explosion, Hellscape, Infernal
Flame, Infernal Shield, Lunar Manifestation, Tasha's Mind Whip, Tasha's
Otherworldly Guise, Varalla's Shadow Missile; AD&D 2e Aura of Discomfort,
Spidercloak Armor, Sunbolt. Psionic powers: Ballistic Attack, Biofeedback
(a `dr` modifier of 2 and AC 1 better), Cell Adjustment, Displacement, Graft
Weapon. Items: 61 magic weapons (SRD base
weapon profile plus the magic bonus and energy riders), 36 worn items
(AC or save bonus for the encounter), 6 activated items with uses per day and
one reaction item.

## Top gaps

`python scripts/importers/codex_other_editions.py --gaps` lists all of them.

| Rows | Reason |
|---:|---|
| 357 | source: no combat effect |
| 65 | source: ability scores not in the row (OCR lost the score line) |
| 62 | needs primitive: casting a spell from an item |
| 52 | needs primitive: advantage or disadvantage |
| 39 | needs primitive: 2e psionic combat (contact, attack and defense modes) |
| 31 | needs primitive: halving damage resistance |
| 26 | source: summoned creature's stat block is not in the entry |
| 26 | needs primitive: attack damage type necrotic |
| 17 | needs primitive: damage rider on own weapon attacks |
| 14 | applies to the sheet's spell attack or save DC |
| 11 | source: no attack or save-damage action in the stat block |
| 10 | needs primitive: summoned ally scaled by spell level |
| 9 | source: hit dice not in the stat block |
| 8 | needs primitive: conjured weapon over a duration |
| 8 | needs primitive: frightened condition |

Converted creatures still list what their cards leave out (special
abilities, legendary actions, reactions, halving resistances); a "Recharge
X-6" action carries the engine's recharge-on-roll rule. The fight prints the list.

## How rows are converted

* **5e creatures.** `codex_other_editions_lib/statblock5e.py` reads AC, HP,
  hit dice, the six scores, CR, speed, saving throws, damage and condition
  immunities, and the Actions section (attacks, save-for-damage cones,
  multiattack, per-day and per-rest uses) into a record shaped like a
  vendor/5e-database monster. `codex_other_editions_lib/creatures.py` builds
  the overlay from dnd5e.py's own pieces (attack_profile, save_action,
  multiattack, saves, base attack) and compiles it through the srd51
  creature layout. Hybrid defense 10 is the same labelled fixture dnd5e.py
  uses. `--build --export PATH` regenerates `data/codex_other_editions/creatures.json`.
* **Spells, items, powers.** Hand translations in
  `data/codex_other_editions/rules.json`, keyed `family|book|name`, each
  with `sha256`, `rule`, `params`, `activation`, `scope` and `omitted`.
  `params` name the sheet inputs: `dc`, `attack`, `damage_bonus`, `level`,
  `slot_level`, `mod`, `power_score`. `compile_entry(family, book, name,
  cost=..., **inputs)` binds them. A row counts as converted only when its
  rule validates in scripts/abilities.py.
* **Conventions.** 5e saves: Dex to Reflex, Con to Fortitude, Int, Wis and
  Cha to Will; a Strength save is a gap. AD&D 2e saves: spell to Will,
  death, poison, paralyzation and petrification to Fortitude, breath and rod
  to Reflex; the DC is a sheet input. A 2e power check (d20 at or under the
  power score) is a `check` with modifier = score and DC 21, which has the
  same probability. A psionic power costs its initial PSPs plus one round's
  maintenance from a `psp` pool on the sheet. Necrotic, radiant and psychic
  damage is fine on energy effects and riders but not as the base damage of
  an attack profile, so those attacks are gaps.
* **Priority.** Rows dnd5e.py already converts (SRD 5.1 stat blocks) are
  not in creatures.json, and this converter returns false for them.

## Receipts

    python scripts/importers/codex_other_editions.py --check --export private/codex-build/engine_data.json

lists committed rows whose text changed in the export and rows the export no
longer has. The tests run that check when the export is present
(`CODEX_EXPORT` overrides the path) and skip it otherwise.

## Sheet abilities (after PR #225)

PR #225 adds `SHEET_KEYS` to `scripts/importers/__init__.py`. Once it is
merged, one entry lets any sheet name these rows directly:

```python
def _codex_oe(name, params, raw):
    from . import codex_other_editions
    params = dict(params)
    cost = params.pop("cost", None)
    rule, receipt = codex_other_editions.compile_entry(raw["family"], raw["book"], name,
                                                       cost=cost, **params)
    return rule, receipt, None

SHEET_KEYS["codex_oe"] = (_codex_oe, {"family", "book"}, False)
```

A sheet ability would then read
`{"codex_oe": "Abyssal Burst", "family": "dnd5e_spell", "book": "Diabolical Designs (5e, 3pp)", "params": {"dc": 15, "cost": {"slot2": 1}}}`;
the sheet declares the pools the rule spends (`psp`, an item's uses).
`codex_other_editions.pools_for(family, book, name, cost)` names them.
