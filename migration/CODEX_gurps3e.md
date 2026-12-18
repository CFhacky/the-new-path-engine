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
    python fight.py warp-hound-g3 hobgoblin --seed 1      # read by hand from the page
    python fight.py scorpion-giant-g3 hobgoblin --seed 1
    python fight.py hobgoblin vs hirudo-g3 leopard-b-g3
    python fight.py --search crocodile                    # find a fighter name
    python fight.py --list          # the GURPS 3e line lists all 758 names

When two books use the same creature name, the later book's card has a tag:
`-b-g3` (Bestiary), `-fb-g3` (Fantasy Bestiary), `-sb-g3` (Space Bestiary), or
`-dino-g3` (Dinosaurs), for example `aurochs-dino-g3`. A creature read by hand
from the page (below) never takes a name another book's creature already had:
`leopard-g3`, `crocodile-g3`, `hippopotamus-g3` and `dinohyus-g3` are still the
Dinosaurs entries and `rat-giant-g3` the Fantasy Bestiary's; the Bestiary's are
`leopard-b-g3`, `crocodile-b-g3`, `hippopotamus-b-g3`, `dinohyus-b-g3` and
`rat-giant-b-g3`.

Spells and magic items compile from code:

    from importers import codex_gurps3e as g3
    g3.compile_spell("Fireball", skill=14, energy=3)        # 3d burning missile
    g3.compile_spell("Major Healing", skill=13, energy=4)   # heals 8
    g3.compile_spell("Shield", skill=12, level=3)           # +3 defense, 6 fatigue
    g3.compile_spell("Agonize", skill=14)                   # resisted by HT: helpless
    g3.compile_spell("Hinder", skill=13, energy=3)          # resisted by HT: Dodge -3
    g3.compile_item("Smiter", st=12)                        # base weapon + Puissance/Accuracy
    g3.compile_item("Sun Staff")                            # casts Fireball at skill 16
    g3.compile_item("Dragonhide", grade="Adult")            # PD 4, DR 6 by the dragon's age

## Counts

| Codex family | Rows with text | Converted |
|---|---:|---:|
| gurps3e_creature | 853 | 758 |
| gurps3e_item | 752 | 84 |
| gurps3e_spell | 766 | 47 |

Run `python scripts/importers/codex_gurps3e.py --markdown` for the full gap
table. The largest gaps:

| Gap | Rows |
|---|---:|
| source: no combat rule in the text (utility or plot item) | 259 |
| source: no combat rule in the text (utility spell) | 74 |
| source: information spell (no combat effect) | 52 |
| needs primitive: enchantment (item creation) | 29 |
| needs primitive: control of the subject's actions by the caster | 18 |
| needs primitive: resistance by another spell's skill | 16 |
| needs primitive: casting time that varies with the energy or subject (fixed multi-second casting is supported) | 13 |
| needs primitive: alternate form | 11 |
| needs primitive: animated servant (Golem) | 9 |

No creature row is left with an "OCR" gap: the 180 rows whose Codex text did
not read were each read on the book's page (see "Stat blocks read by hand").

Wave 4 (blocking spells, durations in seconds, area modifiers):

- **Blocking spells** (Blink, Blink Other, Phase, Phase Other, Deflect
  Missile, Catch Missile, Return Missile, Iron Arm) are `before` rules whose
  one effect is the spell roll (`native_check`) holding `{"op": "cancel"}`
  (`abilities.blocking_cancel`, mirrored in the kernel's `check_effects`).
  On a success the attack misses. The rule spends the defender's reaction
  (one blocking spell per turn) and records its energy as fatigue. Missile
  spells carry `ranged_trigger`; Iron Arm carries `melee_trigger`, which the
  before window answers through `melee_contact` (both engines).
- **Duration in seconds.** One engine turn is one GURPS second, the mapping
  multi-second casting already uses. A spec's `turns` field holds its
  modifiers that many of the holder's turns (`until: "end"`), so 1 minute
  is 60 turns and 10 seconds is 10 turns.
- **Translated:** Ecstasy, Tickle, Body of Stone, Body of Wood, Body of Ice,
  Flight, Hawk Flight, Invisibility, Haste, Rain of Ice Daggers, Rain of
  Nuts and Tangle Growth (an area that puts `dodge -2` on each occupant).
- **Named gaps.** Each reviewed row that stays gapped names its missing
  primitive (`_REVIEWED` in `codex_gurps3e_lib/translate.py`), for example
  vision penalties in an area, barriers, knockback, suffocation, control and
  resistance by another spell's skill.

Corpus-translator batch 1 (120 rows in the pipeline's rank order, each read
in the full-text export; Age, Air-Golem and Create Air, whose export text is
another spell's, were read in the sourcebook PDF):

- **Translated:** Dragonhide (armor whose PD and DR the text gives by the
  dragon's age: `compile_item(..., grade=...)`, default Hatchling) and
  Mountebank's Stick (a Baton with Accuracy +2 and Puissance +2).
- **No-combat verdicts** (`_BATCH1` in `codex_gurps3e_lib/translate.py`):
  81 spells and items whose text states no fight effect now say what they do
  instead, as `source: no combat rule in the text (...)`, the verdict the
  non-combat converter reads.
- **Named gaps:** the rest name the primitive they need (fright check, armor
  divisor, forced All-Out Attack, damage on a failed HT roll, encumbrance,
  time rate in an area and so on) or the missing source value.

Corpus-translator batch 2 (the next 120 spells in rank order, Independence
to Suspend Time, each read in the full-text export; `_BATCH2` in
`codex_gurps3e_lib/translate.py`):

- **Translated:** none. No row's text states a fight effect the engine's
  primitives express as written (Sharpen's damage bonus is limited to cutting
  and impaling weapons and costs by weapon size).
- **No-combat verdicts:** 79 spells (illusions, travel, memory, weather,
  senses, crafts and so on) say what they do instead.
- **Named gaps:** 41 name the primitive they need: alternate form, time rate
  in an area, area expelling a creature type, disabling machines, penalty to
  healing received, spell-resisting areas and walls, summons from random
  demon tables, skill loans, fright check and so on.
- GURPS Magic (3e) rows whose text came from the sourcebook recovery keep the
  recovered_gurps converter's own tag beside this verdict.

Corpus-translator batch 3 (the last 34 spells of the "effect only in the
description" queue, Swim to Zombie Summoning, and the first 86 magic items
the non-combat screen sent back for a combat re-check, Akkanha's Superb
Lighting Rod to Enveloping Bolas; each read in the full-text export;
`_BATCH3` and the WEAPONS/ARMOR/ITEM_GAPS updates beside it in
`codex_gurps3e_lib/translate.py`):

- **Translated (10 items):** weapons on a named Basic Set base (Akkanha's
  rod as a baton; New Caliburn of the Arthurian Ensemble, thrusting
  broadsword Acc +3, Puissance +3; Commander's Sword, Deathlord, Damon's
  Knife, Dathpentl Summoning Dagger; Earthstaff, quarterstaff +2 damage), the
  Avalanche Sling's stated 3d crushing missile to 600 yards (a weapon mode
  may now carry a stated range and Acc), and the PD and DR of Audio Armor
  (1/16) and Dwarven Mail (3/4). What the text states beyond the weapon or
  the armor's numbers is listed in each receipt's `omitted`.
- **No-combat verdicts:** 63 rows (remote senses, weather, travel, cheating
  devices, disguise and so on) say what they do instead. Rows whose text
  still names a combat word stay held by the non-combat screen.
- **Named gaps:** 47 name the primitive or the missing source value:
  underwater combat penalties, remote casting, damage to objects, suffocation,
  poison, daze broken by attack, summoned allies, area modifiers resisted per
  creature, modifiers that grow each turn, falling damage, Magery modifier,
  weapon hit riders and so on.

Corpus-translator batch 4 (the next 120 magic items the non-combat screen
sent back for a combat re-check, Erindir's Endless Path to One Size Fits All
Ring, each read in the full-text export; the WEAPONS, HEALS and ITEM_GAPS
updates under "batch 4" in `codex_gurps3e_lib/translate.py`):

- **Translated (5 items):** the Halitosis Tankard's stated swing+1 crushing
  blow; Il Botte Segrette (thrusting broadsword), Knifeman's Sleeves (thrown
  dagger; the export cuts the row, its end was read in the Magic Items 1 OCR)
  and Maelstrom (bastard sword, +3 to effective skill as Accuracy) on a named
  Basic Set base; Healing Grass heals 1d (a new HEALS table: an item that
  heals a stated amount is one `heal` effect).
- **No-combat verdicts:** 54 rows say what they do instead. Rows whose text
  still names a combat word stay held by the non-combat screen.
- **Named gaps:** 61 name the primitive or the missing source value: size
  change, removal from the fight (gold, cages, the Monster Box), creature-type
  damage, random effect tables, parry-only bonuses, immunity by attack speed or
  material, stored HP pools, storm-only weapons, no-mana zones and so on.

Corpus-translator batch 5 (the next 120 magic items the non-combat screen
sent back for a combat re-check, Padded Box to Toy Airplane, each read in the
full-text export; the WEAPONS, ARMOR and ITEM_GAPS updates under "batch 5" in
`codex_gurps3e_lib/translate.py`):

- **Translated (9 items):** Sirocco (thrusting broadsword, Accuracy +3,
  Puissance +3), the Complete Thief's Kit's knife (large knife, Accuracy +3,
  Puissance +3), the Rapid Firing Crossbow, the Sacrificial Knife, the Spectral
  Javelin and the Tutoring Sword on a named Basic Set base; the Stoneform
  Amulet (PD 2, DR 4), the Metal Tiger Armor (PD 3, DR 5) and the Throne of
  Influence (PD 3, DR 20) as worn protection with stated numbers.
- **No-combat verdicts:** 60 rows say what they do instead. "Permanent
  Possession or Exchange" is not an item: the Magic Items 1 OCR shows it is a
  heading line of the Common Necromantic Spells sidebar.
- **Named gaps:** 51 name the primitive or the missing source value: an
  armor divisor set by the archer's ST (Penetrating Bow), creature-type damage, emotion
  control, vision penalties in an area, vehicles, Old West base revolvers,
  stored fatigue, knockback immunity, magic immunity, removal from the fight
  and so on.

Corpus-translator batch 6 (the last 38 magic items the non-combat screen sent
back, Tree House Latch to Zombie Coffin, 82 spells it sent back, and the
first needs-feature items, each read in the full-text export; the ARMOR,
ITEM_GAPS and SPELL_GAPS updates under "batch 6" in
`codex_gurps3e_lib/translate.py`):

- **Translated (2 items):** Visual Armor (PD 1, DR 8) and the Armor of the
  Grand Caliph (PD 4, DR 9) as worn protection with stated numbers.
- **No-combat verdicts:** 77 rows say what they do, or keep the information
  spell, reaction-only or utility verdict the text bears out. A no-combat
  description no longer holds "; ": the non-combat converter splits a gap on
  it, so a batch 5 description with one was read as a second, unmatched part.
- **Named gaps:** 41 name the primitive or the missing source value: granted
  damage-kind immunity (Resist Acid, Lightning, Sound), seeing invisible
  creatures, facing, barriers, extra arms, hand-location DR, missiles that
  ignore cover, encasement, lasso and web grapples, thrown spells, golems
  and so on.

Corpus-translator batch 7 (needs-feature magic items, Brawler's Gauntlets to
Wound Wand, and spells, Accuracy to Create Animal, each read in the full-text
export; the ARMOR, ITEM_GAPS and SPELL_GAPS updates under "batch 7" in
`codex_gurps3e_lib/translate.py`):

- **Translated (5 items):** Demon Armor (PD 5, DR 8), Equestrian Armor (PD 6,
  DR 12), Nimble Plate (PD 4, DR 6), Strombolt's Armor (PD 5, DR 12) and the
  Wizardly Robe (PD 1, DR 6) as worn protection with stated numbers; their
  attribute spells stay listed as omitted (no approved GURPS attribute
  conversion).
- **Re-read verdicts:** the Superior Sledgehammer will not strike living
  things (no combat). Rows the earlier default called utility now name what
  they need: a Darkness globe (Nightwand, Nightlight), the Djinni Ring's Body
  of Air, the Mystic Mists' Fright Check, the Sentry's Helmet's head DR, the
  Undersea Golem and Theft-Proof Tapestries as created foes, the Narcissus
  Window's helplessness, and the Gate Gun's and Devastator Crossbow's
  non-Basic-Set guns. The Octopus Harness, The Mangier and Corpulence get
  exact primitives (extra arms, damage-type change, girth level change).
- **Kept gaps:** the other rows' gaps match the text (attribute and skill
  modifiers, hit-location DR, armor divisors, golems, enchantments, alternate
  forms, control, resistance by another spell and so on).

Corpus-translator batch 8 (needs-feature spells, Create Object to Mollusk
Control, each read in the full-text export; the SPELL_GAPS update under
"batch 8" in `codex_gurps3e_lib/translate.py`):

- **No-combat verdicts (15):** Create Object, Duplicate, Crystal Ball, Cure
  Disease, Enchant, Hair Growth, Heat, Hideaway, Leak, Lighten, Limit, Link,
  Lockmaster, Maintain Spell and Manastone state no fight effect. Hair Growth
  and Maintain Spell are held by the non-combat keyword screen. Nine others
  are held by the recovered-text converter's own gap.
- **Exact gaps:** Create Warrior and Golem as created allies (with the stated
  numbers), Dancing Shield and Dancing Weapon as animated items, the
  Defending Shield, Defending Weapon, Deflect, Fortify and Ghost Weapon
  enchantments with their bonuses, Drunkenness and Light Jet as DX/IQ
  modifiers, Gauntness as a girth change, Effigy as spell redirection,
  Homunculus as remote casting, Keen Ears, Eyes and Nose as sense-roll
  modifiers (as the Dull spells), Lesser Wish as a die-roll override, Loyal
  Sword as a returning weapon, and Lure as forced movement toward a hex. Light
  Jet's old gap named an HT roll that the text does not have.
- **Kept gaps:** the other rows' gaps match the text (control, stun, daze,
  attribute and sense modifiers, damage riders, damage auras, knockdown,
  vision areas, removal from the fight, resistance by another spell and so
  on).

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
- **Stat blocks read by hand.** 180 creature rows did not read because the
  Codex text is damaged: a label or digit lost, two columns or two entries run
  together, or a Damage cell printed `*` with the figure in the description.
  Each was read on the rendered page of the book (the `_text` OCR is the same
  damaged source). 101 readings are in the private repair store
  (`private/source-repairs/codex_gurps3e.json`, `_source_repair.py`) under a
  source that begins `hand correction`; the build parses a reading with the
  same parser and uses it alone, without the row's Codex fields (those hold
  wrong values that read without complaint: Beaver ST 12 where the page prints
  1-2, a DR 44 that is 3/4, another entry's damage). A reading applies only
  while the row's text still hashes to the sha256 it was made for. Git gets
  the parsed numbers and two receipts (the row's sha256, and the reading's
  sha256 with the PDF and page index).
  - **85 are fighters.** A hand reading is taken as printed: the OCR
    plausibility limits do not apply to it (the Space Bestiary prints DR 120
    for the Core Crawler and DR 400 for the Warp Hound).
  - **Forms the parser learned**, each tried only where the earlier passes
    read nothing, so no creature that already converted reads differently:
    the Fantasy Bestiary's `Sp/Dodge:` label; a Damage cell that ends its line
    (the Bestiary's dinosaur blocks print no Origin cell); a Speed printed as
    a dash (vacuum dwellers: no Move, Dodge as printed); flat damage
    (`1 hit*`, `2 hits`, `1 cr`: the card rolls `2d1`, always 2, with the
    Fury bonus die off, since a one-sided die always shows its maximum); damage by ST
    (`Thrust-1 imp` at the block's ST from the Basic Set damage table, which
    3e and 4e share).
  - **95 stay gaps, each with the reason the page gives**
    (`data/codex_gurps3e/hand_gaps.json`, applied while the row's sha256
    matches; a reviewed reason wins over the parse). 62 are `source:` gaps:
    the book prints no attack (a dash, `0` or `none` for Damage, or a harmless
    creature), no damage figure, or no DX or Dodge; one entry runs onto a page
    the scan lacks. 33 are `needs primitive:` gaps: venom with no wound of its
    own (an HT roll against damage over time), blood or acid drain on a held
    or sleeping victim, grapple and drowning or choking, swarms, bite damage
    from ST (Moray Eel, Dog), damage equal to a contest margin, a creature
    that only casts spells, invulnerability, a fright check. 16 of these
    have a reading in the store and wait only for the primitive.
  - Where the block prints `*` for Damage, only a strike the description
    states for a figure (dice with a damage type, or flat hits) becomes an
    attack; a venom, a drain per minute or an effect on a grappled victim does
    not. Dice printed in the Damage cell itself convert as printed, as they
    always have (the Hoop Snake's `4d*` is venom by its description).
  - Load staged readings and rebuild (the export and the store are private):

        python scripts/importers/codex_gurps3e.py --hand ../private/codex-build/engine_data.json ../private/source-repairs/staging/gurps3e_final.json
        python scripts/importers/codex_gurps3e.py --build ../private/codex-build/engine_data.json

    `--hand` keeps every other entry of the store; `--repair` (the Creature
    Table lines) keeps the hand readings.
- **Spells.** `codex_gurps3e_lib/translate.py` translates 16 combat spells
  into the `abilities.py` vocabulary.
  - Touch spells: Shocking Touch and Burning Touch.
  - Jets: Steam Jet, Acid Jet and Flame Jet.
  - Missile spells: Fireball, Lightning, Acid Ball, Sunbolt, Stone Missile,
    Ice Sphere and Ice Dagger.
  - Healing: Minor Healing and Major Healing.
  - Defense: Shield and Reflexes.
  - Resisted, each a `quick_contest` of the spell skill against the subject's
    HT: Agonize (Grimoire; overcome, the subject is helpless, `skip`, for the
    encounter) and Hinder (Magic; Dodge -1 per point of energy, 1 to 4, for the
    encounter; the Move reduction is omitted, the engine has no Move modifier).

  - Multi-second (rule key `seconds`, see below): Breathe Fire, Breathe
    Steam, Spit Acid and Lightning Stare (2-second jets), Frostbite (3 s,
    resisted by HT, cold damage), Sickness (4 s, resisted by HT, the subject
    loses its turns).
  - Area, through the persistent area op (`area`, pulse `occupant`): Rain of
    Stones (1d-1 crushing) and Hail (1d-2), intensity 1 or 2 per hex ring,
    radius `3 * (rings - 1)` ft (minimum 1), one minute, cost base x
    intensity x rings with the book's minimum.

  Damage and healing scale with the energy spent, and fatigue equals the
  energy cost. Every other spell is classified into a named gap: area effect
  not translated, enchantment, information, blocking, a casting time that
  varies, or utility. A spell whose only obstacle was its fixed casting time
  now says so (`source: effect only in the description ...; the N seconds
  casting time is supported`).

- **Multi-second casting.** Rule key `seconds: N` (scripts/abilities.py
  `validate_seconds`, `Turn.concentrate`; native/src/turn.rs `concentrate`;
  tests/test_multi_second_casting.py). One engine turn is one GURPS second.
  GURPS Basic Set 4e p. B236: the first main action starts the casting (unit
  record `casting`), each later own main action is a Concentrate, and the
  Nth fires the rule with its fatigue and effects. Another declared main
  action aborts at no cost; a passed or lost turn loses it. Injury or a
  rolled active defense since the last second calls for Will-3 (p. B366;
  Will from `native_attributes`, falling back to IQ); failure loses the
  spell. `ready_time: true` marks a Ready rather than a Concentrate (4e
  Takes Extra Time) and skips the Will roll.

- **Resisted spells.** The `quick_contest` effect (scripts/abilities.py and
  native/src/turn.rs, tests/test_quick_contest.py) is the Resisted Spells rule
  of GURPS Basic Set 3e (revised) p. 150-151: the caster's 3d6 roll against
  the spell skill (a critical success works outright; over 16 the caster rolls
  against 16 or the subject's resistance, whichever is higher; the rule names
  a living subject, but the turn has no living flag, so the cap applies to
  every subject), then the
  subject's roll against its resisting attribute from the card's
  `native_attributes` (Will falls back to IQ, as GCS derives it). The subject
  resists when it makes the roll by at least the caster's margin: ties go to
  the subject (Quick Contest, p. 87). 17 and 18 always fail (p. 45); critical
  successes as p. 86. Converted 3e and GCS creature cards carry their
  attributes as `native_attributes`. Not modelled: the -1 per hex range
  penalty of a regular spell (p. 149; the caller folds it into `skill`), Magic
  Resistance and Strong or Weak Will, and critical failure. A resisted row that
  still does not convert names what it needs beyond the contest
  (`translate.resisted_gap`): a GURPS stun, control of the subject, an
  attribute modifier, multi-second casting, an area, a duration in seconds (no
  GURPS second to engine turn mapping is ruled), or a resistance that is not
  an attribute.
- **Items.** 31 magic weapons map to a GURPS Basic Set weapon (resolved
  through GCS with `strict_book`). Accuracy adds to skill and Puissance adds
  to damage, and Might adds ST. The Sun Staff casts Fireball. Other items get
  a named gap.

## Committed data and receipts

`scripts/importers/data/codex_gurps3e/creatures.json` and `rules.json` contain
numbers, gap tags and translation keys only. Each row carries the sha256 of the
row's full Codex text as its receipt. A creature filled from the Space
Bestiary's Creature Table or read by hand from the page also carries a `repair`
receipt: the sha256 of the private repair text and where it was read.
`hand_gaps.json` holds the hand-reviewed gap reasons. No source prose is
committed.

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
- the hand-read card shapes (flat damage, damage by ST, DR above 100, no
  Move), attacking a hobgoblin and struck back

The hand-reading tests build their rows and readings in the test, so they run
without the private store: a reading replaces the row and its fields, applies
only to the row text it was made for, a reviewed gap wins, and loading staged
readings keeps the rest of the store.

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
