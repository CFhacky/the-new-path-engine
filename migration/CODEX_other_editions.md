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
| dnd5e_creature | 517 | 19 (dnd5e.py, SRD 5.1) | 471 (19 + 452) | 46 |
| dnd5e_item | 575 | 0 | 134 | 441 |
| dnd5e_spell | 102 | 0 | 21 | 81 |
| ad2e_psionic | 150 | 0 | 6 | 144 |
| ad2e_spell | 72 | 0 | 5 | 67 |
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

## Corpus-translator batch 1 (8 December 2026)

The first batch of the corpus-translator pass over this lane (120 rows in
rank order) moved the counts above to **435 converted creatures** (was
381 after #237) and **118 converted items** (was 104):

* **Stat-block reader.** Scores printed on one line after the STR ... CHA
  header ("11 (+0) 18 (+4) ...", each modifier checked against its score),
  a soft hyphen at a line break (a word split across two lines), a hit
  line with no average
  ("Hit: (1d10 + 3)"), an alternative bonus after the attack bonus ("+2 to
  hit (+5 to hit with shillelagh)", noted as not applied) and "two melee
  weapon attacks" in a multiattack. 14 more creatures convert from their own
  row text.
* **Source repairs.** OCR-damaged or truncated stat blocks are re-read from
  a private clean copy (`scripts/importers/_source_repair.py`, store
  `private/source-repairs/codex_other_editions.json`): the sourcebook page
  (PDF text layer or the page image) or the row's own misread digits
  corrected where the row's totals confirm them ("21dd8" as 21d8 when
  21d8 + 147 averages the printed 241 HP). `creatures.json` keeps only the
  repair's sha256 and place (`"repair": {"sha256", "source"}`); 41 creatures
  carry one (40 of them convert; the Breath Drinker still needs a necrotic
  attack profile). A creature keeps the fighter name it already had when an
  earlier-sorting row newly converts.
* **Items.** Eleven worn items that add to spell save DCs carry a
  `spell_dc` modifier (the item's spell attack bonus is listed as omitted:
  the engine has no spell-attack-only modifier); Twin Moons is a thrown
  dagger with its Full Moon radiant rider; Wings of the Fallen a 40-foot
  `flight` modifier.
* **Precise gaps.** Item summons wait on "needs primitive: summoning from
  an item" (the summon primitive runs through a spell casting's level and
  concentration), summoning tables whose count depends on the creature
  rolled, spell bonuses limited to some spells, 5e conditions (frightened,
  poisoned, paralysed) and 5e resistance to nonmagical weapon damage.

## Corpus-translator batch 2 (9 December 2026)

The next 120 rows in rank order, each re-read in full: **3 converted, 31
non-combat, 86 blocked** with a precise gap. Converted items (121, was 118):
the Scimitar of the Arcanaweave (+2 scimitar, 2d4 with a 2d6 necrotic
rider), the Screaming Lantern (a 20-foot `area` that deals 1 sonic to each
enemy starting its turn inside) and Baba Yaga's pestle (a +3 quarterstaff).
The 26 creatures in the batch stay gaps on a necrotic or radiant attack
profile (5e kinds keep their names; a profile's `damage_kind` has neither).
New precise gaps: item true sight and darkvision (actor settings only),
frightened-condition immunity from an item, underwater combat, one save for
two damage types, healing to full, verbal-spell suppression outside a silent
zone, moving through creatures and walls, and the Wild Magic Surge table.
Non-combat rows keep "source: no combat effect"; those whose text names a
combat word stay screened by `noncombat.py` for a combat re-check.

## Corpus-translator batch 3 (9 December 2026)

The next 120 rows in rank order, each re-read in full: **7 converted, 3
non-combat, 110 blocked** with a precise gap. Converted items (128, was 121):
the Bloodwell Vial (+1 `spell_dc`, the uncommon vial) and the Infernal Flame
Staff (+2 `spell_dc`), the Backpack of Flying (2 charges: 1d4 + 2 fire within
5 feet), the Belt of Naked Invisibility (ordinary invisibility, ended by an
attack), the Booster Hook (a ranged 1d10 + Dexterity attack, 3 charges a
day), the Candle of Protection (a 20-foot `area` dealing 1d6 radiant to undead
that start a turn in its light) and the Infernal Amulet of Blood Pact (+2 to
attack rolls and saves for the fight). Rows whose old gap named the wrong
primitive were corrected: hit-point pool sleep and blindness, condition
immunity granted to an area, forced movement, vehicles, spell-slot theft,
conjured weapons that attack over a duration, set base armour class,
Metamagic-triggered riders, cone and line areas, and random tables. The
Bow of Melodies stays blocked on damaged OCR. Seven rows given a no-combat
verdict here are held by `noncombat.py` on another converter's verdict or a
combat word in the text; three are recorded as non-combat.

## Corpus-translator batch 4 (9 December 2026)

The next 120 rows in rank order, each re-read in full: **7 converted, 9
non-combat, 104 blocked** with a precise gap. Converted (items 134, was 128;
spells 16, was 15): the Infernal Pocket Watch (+2 `initiative`), the
Kaleidoscope Shooter (3 charges: 2d12 psychic, half on a DC 15 Wisdom save;
the stun is left out), Matalotok (a warhammer whose every hit bursts for 3d6
cold within 30 feet, an `on_hit` energy effect), the Reveler's Concertina
(+2 `spell_dc`), the cursed +1 shield of The Book of Many Things (its fixed-1
initiative curse is listed as omitted), the Steelsilk Mantle (a once-a-day
reaction: half cover, +2 AC, against the triggering attack) and the Cursed
Ground spell (a 10-foot `area` on a visible enemy: 2d6 necrotic, +1d6 per slot
above 2nd, to each enemy starting its turn inside unless it makes a
Constitution save). Gaps that said "no combat effect" for rows that petrify,
blind, restrain, paralyse, frighten or incapacitate now name the 5e
condition; others now name a random effect table, a fixed initiative die, a
barrier against creature types, a polymorph of another creature, an
imprisonment item, a buff on another creature, or a missing save DC (the
Wheel of Burning). Damage auras (Blight Aura, Flame Wreath) stay blocked: an
`area` stays where it was cast, and these move with the caster. The Rod of
Hellish Flames text is merged with the next item in both the OCR and the PDF
text layer; its readable part needs halving resistance and a spell cast from
the rod, so it stays blocked.

## Corpus-translator batch 5 (9 December 2026)

The next 120 rows in rank order, each re-read in full: **22 converted, 37
non-combat, 61 blocked** with a precise gap.

Spells (21, was 16). Infernal Rebuke and Riposte are `hurt` reactions: during
a hurt reaction the engine's opponent is the creature that dealt the damage
(roster `other`), the way the Fire Riposte maneuver already uses it, so
"reaction damage to the attacker" is not a missing primitive. Infernal Rebuke
deals fire equal to the caster's spellcasting modifier (`mod`) unless the
attacker makes a Dexterity save; Riposte deals 5d4 force, +3d4 per slot above
1st, half on a Dexterity save. Lesser Soul Leech compiles its 2d10 necrotic
(+1d10 per slot above 2nd, Constitution half); the caster's healing is listed
as omitted. Mystic Lash compiles the melee spell attack made when the whip
appears (4d10 lightning, 6d10 with a 7th-level slot); the stun and the
repeated attacks are omitted. Unholy Dominion compiles its Hellfire Wreath
form (a 120-foot `area`, 4d6 fire to each enemy starting its turn inside);
the disadvantage aura and the other forms are omitted.

Creatures (452, was 435). Seventeen Descent into Avernus stat blocks whose
score lines the OCR lost were read from the printed page of the PDF (page
image, the book has no text layer) and stored as private source repairs: the
abyssal chicken, bone whelk, fist of Bane, hellwasp, hollyphant, iron consul,
Krull, merregon, Mortlock Vanthampur, night blade, Nine-Fingers Keene,
nupperibo, Thavius Kreeg, Ulder Ravengard, the white abishai, Yeenoghu and
Tiamat (the row named "a — SEL"). Hit dice misread in the row (iron consul
6d3, merregon 608, Ulder 15d, hellwasp 8d10 + 3) and attack lines the OCR
broke (night blade's dagger, the nupperibo's bite, Tiamat's claw and tail)
come from the same page; each receipt names the page. Thurstwell Vanthampur
(its only attack, Sacred Flame, is save damage in prose the parser does not
read) and the tressym (a flat 1-point claw) are repaired but stay gaps.

Non-combat (37). The Complete Psionics Handbook powers held for a combat
re-check by a word in the text (disease, heal, attack, poison) were re-read;
the senses, travel, information and healing-in-trance powers state no fight
effect. Blocked rows now name what they need: a penalty or bonus against gaze
or sonic attacks only (All-Round Vision, Feel Light, Feel Sound), a field that
negates energy spells and missiles (Stasis Field), a multiplier on another
power (Magnify), a contingent teleport out of the fight (Teleport Trigger),
paired portals (Dimensional Door), weakening an opponent's weapon (Soften,
Molecular Manipulation), damage only to mindless undead and objects
(Detonate), restoring an undead to life (Gift of Life). The Tasha's summon
spells stay blocked on a spirit scaled by spell level; the boons and wreaths
on weapon riders and damage auras.

## Corpus-translator batch 6 (9 December 2026)

The next 120 rows in rank order (the AD&D 2e spells held for a combat re-check
and the Complete Psionics Handbook powers already blocked), each re-read in
full: **3 converted, 36 non-combat, 81 blocked** with a precise gap.

Converted. Acid Bolt (FOR2) compiles its direct hit: a ranged attack roll
against one creature within 200 yards for 4d4 acid; the 2d4 splash in the
20-foot danger zone and the later-round damage (the row's text breaks off
there) are omitted. Spellsong (FOR2) compiles its healing form, 1d4+1 hit
points to the caster. Combat Mind is an `initial` initiative modifier of +1
(the 2e "-1 bonus" on a low-rolls-first die): initial effects cannot spend
PSPs or roll a check, so the rule stands for the power already maintained
when initiative is rolled, and the sheet pays the 5 PSPs and makes the power
check before the fight. The bonus for the psionicist's whole side is omitted.

Non-combat (36). Of the 2e spells held for a combat re-check: movement and
climbing (Air Tread, Cling, Spider Climb, Improved Spider Climb, Passweb,
Spider Leap, Stone Walk, Skyhook), concealment and disguise (Conceal Item,
Masque Mask), divination and messages (Corpse Whisper, Eyes of the Undead,
Mindtouch, Spidereyes), Construction, Continual Faerie Fire (paints light on
an object or area), Soul Freedom (an alignment change) and Zone of Deception.
Telepathic powers whose effect is information or communication only (ESP,
Identity Penetration, Incarnation Awareness, Mindlink, Probe, Post-Hypnotic
Suggestion, Daydream, False Sensory Input, Telempathic Projection, Psychic
Drain on sleeping hosts) no longer wait on the psionic-combat primitive.

Blocked. New gaps name what the rows need: protection against teleportation
(Time/Space Anchor), morale and flight (Call of Despair, Song of Battle),
contingent healing at 6 hit points (Cloak of Gaer), immunity to
mind-affecting effects, conditions, entanglement or poison (Cloak of
Insanity, Feign Undead, Immunity to Adherence, Venom Immunity), poison- and
charm-only save bonuses (Immunity to Spider Venom, Deceive Prying), forced
movement (Repulsion), compelled attacks on allies (Discord), turning undead
(Living Ward, Revenance), a gaze aura (Nymph's Aura), slowing and Strength
loss in an area (Web of Shadows), the 2e save vs. paralyzation (Ultrablast).
Two rows whose heading the extraction lost (their text is Spellweb and
Zin-carla, split across columns) stay blocked as damaged sources: the row
name cannot be repaired from the converter. The remaining psionic and
Menzoberranzan/FOR2 rows keep their earlier gaps after re-reading.

## Top gaps

`python scripts/importers/codex_other_editions.py --gaps` lists all of them.

| Rows | Reason |
|---:|---|
| 266 | source: no combat effect |
| 28 | needs primitive: 2e psionic combat (contact, attack and defense modes) |
| 27 | needs primitive: attack damage type necrotic |
| 26 | needs primitive: advantage or disadvantage |
| 25 | needs primitive: casting a spell from an item |
| 15 | needs primitive: damage rider on own weapon attacks |
| 15 | needs primitive: halving damage resistance |
| 13 | source: ability scores not in the row |
| 9 | needs primitive: summoned ally scaled by spell level |
| 8 | source: summoned creature's stat block is not in the entry |
| 8 | needs primitive: frightened condition |
| 7 | needs primitive: conjured weapon over a duration |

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
  uses. `--build --export PATH` regenerates `data/codex_other_editions/creatures.json`,
  parsing a row from its private source repair when one applies.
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
