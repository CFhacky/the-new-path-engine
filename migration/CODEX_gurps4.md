# GURPS 4e Codex converter

`scripts/importers/codex_gurps4.py` makes executable the GURPS 4e Codex rows that the GCS converter ([IMPORT_gcs_gurps.md](IMPORT_gcs_gurps.md)) leaves out. It covers six families: `gurps_creature`, `gurps_spell`, `gurps_trait`, `gurps_gear`, `gurps_technique` and `gurps_skill`. It is a plug-in of `scripts/importers/` (NAME `codex_gurps4`). For any row `gcs_gurps` already converts, `codex_converted` returns False and `codex_gap` returns None, so the GCS rule stays the one in use.

## What you can run

Every converted statblock is a fight card named `<slug>-g4`. Where the same name occurs in more than one book, the slug also carries the book. `fight.py` finds these cards after its other creature lookups:

    python fight.py dog-g4 vs giant-spider-g4 --seed 3
    python fight.py hobgoblin vs hydras-g4 --count 10
    python fight.py --list                       # prints the GURPS 4e Codex creatures too
    python scripts/importers/codex_gurps4.py fight bronze-spider-g4 vs hydras-g4

A sheet opts into a translated prose row with its parameters and pastes the returned rules into `abilities`:

    rules, receipt = codex_gurps4.compile_spell("Major Healing", level=13, energy=3)
    rules, receipt = codex_gurps4.compile_spell("Explosive Fireball", level=14, energy=6, magery=2, attack=4)
    rules, receipt = codex_gurps4.compile_trait("Teeth", st=20, attack=5)
    rules, receipt = codex_gurps4.compile_technique("Arm or Wrist Lock", base=14, points=2)

Each call checks the row's limits (for example, Major Healing costs 1 to 4 energy) and validates the rule with `scripts/abilities.py` before returning it. The receipt names the Codex row, the sha256 of its full text, the parameters, and what the rule leaves out.

## Where the rules come from

The source is the owner's private full-text Codex export (`engine_data.json`, read through `scripts/rule_sources.py`). None of its text is committed. `scripts/importers/data/codex_gurps4/` holds only engine data:

* `creatures.json`: one fight card per statblock, plus the sha256 of that row's full text.
* `rules.json`: one rule template per hand-translated row, with its parameters, a sample, limits, the omitted parts and the sha256 receipt.
* `gaps.json`: a named reason for every other row of the six families.

Creatures go through one deterministic parser (`codex_gurps4_lib/statblock.py`). It takes the statblock whose ST, DX and HT match the row's own fields, and reads:

* HP, or ST when HP is not printed (B16);
* Dodge;
* the best Parry, used as the hybrid `defense`;
* DR;
* one attack profile per attack line, with dice, adds, damage type, armor divisor, and range for ranged innate attacks.

Burning and corrosive damage map to fire and acid. An attack the parser cannot read, an affliction, or an area attack is left out and listed under `omitted`. Wounding multipliers, trait modifiers and the GURPS attributes are listed the same way. When a creature has no attack lines, its natural-weapon traits (Teeth, Claws, Strikers) are compiled with `gcs_gurps.compile_trait` at its ST, using its Brawling or DX skill. Extra Attack becomes a first ability that swings the best melee attack N+1 times. The d20 values (AC, touch, initiative, saves and attack bonus) are the `gcs_gurps` labelled fixture, the same one GCS creatures use. That fixture is not a ruling ([GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md)).

Prose rows are hand translations (`codex_gurps4_lib/translations.py`) into `abilities.py` rules:

| Kind | Rows | Engine rule |
|---|---|---|
| missile and melee spells (Concussion, Explosive Fireball, Explosive Lightning, Winged Knife, Burning Touch, Shocking Touch) | 6 | `native_check` against the spell skill; success fires a `profile`; energy paid as rule `fatigue` |
| healing spells (Minor Healing, Major Healing, Lend Vitality, Stop Bleeding) | 4 | `native_check`, then `heal` |
| one-second buffs (Shield, Reflexes, Flaming Armor, Shuriken Leaf) | 4 | `native_check`, then an encounter `mod` |
| pre-cast buffs (Flaming, Icy and Lightning Weapon or Missiles, Sharpen, Invisibility, Haste, Flight, Hawk Flight) | 11 | `initial` fixed self `mod` |
| traits (Teeth, Vampiric Bite, Invisibility, Flight, Enhanced Defenses) | 5 | `profile` at the wielder's ST, or encounter `mod` |
| gear (Shield Bash, Dueling Polearm) | 2 | `profile` |
| techniques (Arm or Wrist Lock, Lower-Body Head Lock, the Combination and Retain Weapon rows) | 7 | `native_check` at default + points, capped (Combinations pay one extra point per attack before the first level) |
| skill (Enthrallment) | 1 | `native_check` at Will |

A row counts as converted only when its rule, compiled at its sample parameters, validates in `abilities.py`.

## Counts

Converted rows of the whole GURPS 4e Codex, as reported by `scripts/corpus_coverage.py` with the export. "Before" counts only `gcs_gurps`. "After" adds this converter.

| Codex family | Rows | Converted before | Converted after |
|---|---:|---:|---:|
| gurps_creature | 472 | 20 | 385 |
| gurps_spell | 557 | 12 | 37 |
| gurps_trait | 474 | 7 | 12 |
| gurps_gear | 204 | 151 | 153 |
| gurps_technique | 112 | 102 | 109 |
| gurps_skill | 263 | 262 | 263 |

The tables below come from `python scripts/importers/codex_gurps4.py --markdown`. They cover only the rows that are this converter's to handle, meaning the rows GCS leaves out.

| Codex family | Rows here | Converted |
|---|---:|---:|
| gurps_trait | 462 | 5 |
| gurps_spell | 541 | 39 |
| gurps_creature | 452 | 375 |
| gurps_skill | 1 | 1 |
| gurps_technique | 10 | 7 |
| gurps_gear | 53 | 35 |

| Gap | Rows |
|---|---:|
| no fight-turn effect (social, sensory, background or self-control trait) | 273 |
| no fight-turn effect (utility spell) | 104 |
| source: area spell effect only in the description (no hand translation; persistent areas are supported) | 72 |
| no fight-turn effect: Information spell | 49 |
| needs primitive: GURPS skill modifier (the d20 skill modifier names D35E skills; GURPS native checks read no modifier) | 42 |
| needs primitive: situational modifier | 36 |
| source: effect only in the description (no hand translation; the 10 seconds casting time is supported) | 33 |
| source: effect only in the description (no hand translation; the 3 seconds casting time is supported) | 30 |
| needs primitive: reaction modifier | 24 |
| needs primitive: casting time that varies with the energy or subject (fixed multi-second casting is supported) | 19 |
| source: effect only in the description (no hand translation; the 5 seconds casting time is supported) | 19 |
| source: effect only in the description (no hand translation; the 2 seconds casting time is supported) | 18 |
| no fight-turn effect: item enchantment | 16 |
| needs primitive: DR against one damage type | 14 |
| needs primitive: telekinesis or mental attack | 14 |
| source: effect only in the description (no hand translation; the 1 minute casting time is supported) | 14 |
| needs primitive: GURPS HP, consciousness or death-check modifier | 10 |
| needs primitive: self-control roll | 9 |
| needs primitive: sense or check modifier | 9 |
| source: effect only in the description (no hand translation; the 30 seconds casting time is supported) | 9 |
| source: effect only in the description (no hand translation; the 4 seconds casting time is supported) | 9 |
| source: statblock states no attack | 8 |
| needs primitive: GURPS skill modifier | 7 |
| needs primitive: GURPS vision penalty in an area (engine clouds are d20 concealment) | 7 |
| needs primitive: affliction, binding or contest attack | 7 |
| needs primitive: alternate form | 7 |
| needs primitive: regeneration and healing rate | 7 |
| affects inanimate objects only | 6 |
| needs primitive: energy resistance modifier | 6 |
| needs primitive: spellcasting power | 6 |
| needs primitive: GURPS attribute modifier | 5 |
| needs primitive: hit-location DR | 5 |
| needs primitive: area or aura innate attack | 4 |
| needs primitive: binding attack | 4 |
| needs primitive: blinding attack resisted by HT | 4 |
| needs primitive: reroll of any roll | 4 |
| source: statblock states no attack (basic Thrust and Swing only, no weapon) | 4 |
| needs primitive: FP pool restore | 3 |
| needs primitive: burning damage that armor protects against (typed packet with DR) | 3 |
| needs primitive: grapple then contest damage (Constriction Attack) | 3 |
| needs primitive: insubstantial state | 3 |
| needs primitive: knockback | 3 |
| needs primitive: knockdown and footing | 3 |
| needs primitive: per-weapon damage modifier | 3 |
| needs primitive: single-attack PD or DR bonus | 3 |
| source: effect only in the description (no hand translation; the 10 minutes casting time is supported) | 3 |
| source: no GCS record of this name | 3 |
| needs primitive: GURPS attribute modifier (basic_move; no approved conversion to the d20 ability-score modifier) | 2 |
| needs primitive: attacker skill modifier | 2 |
| needs primitive: die-roll modifier (Bless, Curse) | 2 |
| needs primitive: drain of HP or FP to the caster | 2 |
| needs primitive: extra maneuver per turn | 2 |
| needs primitive: fatigue damage | 2 |
| needs primitive: forced movement away from the caster | 2 |
| needs primitive: missile immunity or reflection | 2 |
| needs primitive: size change | 2 |
| needs primitive: skipped turns (time displacement) | 2 |
| needs primitive: stun or deafness resisted by HT | 2 |
| statblock: no attack line | 2 |
| needs primitive: DR against one kind of attacker (ethical category) | 1 |
| needs primitive: GURPS attribute modifier (st; no approved conversion to the d20 ability-score modifier) | 1 |
| needs primitive: GURPS vision penalty in an area and temperature-control aura | 1 |
| needs primitive: affliction (daze and stun emanation) | 1 |
| needs primitive: affliction (resisted, non-damaging attack) | 1 |
| needs primitive: affliction (sleep aura resisted by HT); its Digest corrosion hits sleeping victims only | 1 |
| needs primitive: affliction (stunning emanation resisted by HT, fish only) | 1 |
| needs primitive: affliction (stunning, hearing-based); Staff damage not printed | 1 |
| needs primitive: affliction and aura damage on contact (Consume: Affliction 1, Corrosion Attack 1d; Aura) | 1 |
| needs primitive: affliction and toxic aura (Radiation: Affliction 3, Toxic Attack 1d; Aura) | 1 |
| needs primitive: area damage only while moving | 1 |
| needs primitive: armor-ignoring untyped damage | 1 |
| needs primitive: attack usable only in direct sunlight (Sun Beam) and affliction (Glare) | 1 |
| needs primitive: attacker skill modifier (-1 per energy to attacks on the subject, at most -5) | 1 |
| needs primitive: aura damage on contact (Burning Attack 3d; Area Effect 2 yards; Aura) | 1 |
| needs primitive: aura damage on contact (Corrosion Attack 2d; Aura; Melee Attack) | 1 |
| needs primitive: aura damage on contact (Heat: Burning Attack 1d; Always On; Aura) | 1 |
| needs primitive: barrier | 1 |
| needs primitive: barrier (no spirit or insubstantial being may cross) | 1 |
| needs primitive: binding attack (Binding 10; Aura) and aura damage on contact | 1 |
| needs primitive: binding attack (Binding 12, then 1d+2 cr per second to the grappled) | 1 |
| needs primitive: binding attack (Binding 20; Aura) | 1 |
| needs primitive: blocking spell limited to a damage type | 1 |
| needs primitive: contest against the attacker's DX | 1 |
| needs primitive: control of the subject's actions by the caster (Mind Control, hearing-based) | 1 |
| needs primitive: damage resisted by an HT roll (Cutting Attack 1 HP; Contact Agent; Resist HT) | 1 |
| needs primitive: damage to an attacker that strikes or grapples it (Quills); Quillshot range not printed | 1 |
| needs primitive: damage to an attacker that strikes or grapples it (Quills, a defensive spine) | 1 |
| needs primitive: damage to an attacker that strikes or grapples it (Spines, a defensive spine) | 1 |
| needs primitive: emanation that spares the attacker (Heat Pulse: Burning Attack 4d; Area Effect 12 yards; Costs 4 FP) | 1 |
| needs primitive: ending stun and waking sleepers (HT roll at the caster's margin) | 1 |
| needs primitive: extra limb attacks | 1 |
| needs primitive: fatigue damage (Heat Leech: Fatigue Attack 1d) and temperature-control aura | 1 |
| needs primitive: fright check | 1 |
| needs primitive: fright check (Terror, hearing-based) | 1 |
| needs primitive: grapple then contest damage | 1 |
| needs primitive: grapple then contest damage (Constriction Attack with Wrench Limb) | 1 |
| needs primitive: grapple then contest damage (Constriction Attack, Engulfing) | 1 |
| needs primitive: guided floating missile | 1 |
| needs primitive: heal to full HP | 1 |
| needs primitive: insubstantial state (striking insubstantial spirits) | 1 |
| needs primitive: pain and stun immunity | 1 |
| needs primitive: poison | 1 |
| needs primitive: radiation dose | 1 |
| needs primitive: spell roll as an active defense | 1 |
| needs primitive: suffocation | 1 |
| needs primitive: summoned ally | 1 |
| needs primitive: toxic damage (Poison Skin: Toxic Attack 2d; Aura; Resist HT-5) | 1 |
| needs primitive: toxic damage (Spores: Toxic Attack 1d; Area Effect 4 yards; Respiratory Agent) | 1 |
| needs primitive: toxic damage (Sting: Toxic Attack 3d; Aura; Contact Agent) | 1 |
| needs primitive: toxic damage (automatic 1 point sting, no roll) | 1 |
| needs primitive: underwater-only attack with double knockback (Pressure Wave; Jet range not printed) | 1 |
| needs primitive: weapon created by a spell | 1 |
| no fight-turn effect: Information spell (Knowledge college cross-reference) | 1 |
| no fight-turn effect: Information spell (a craft spirit answers questions) | 1 |
| no fight-turn effect: doubles a crop's yield | 1 |
| no fight-turn effect: eases teleport travel to an area | 1 |
| no fight-turn effect: halves a crop's yield | 1 |
| no fight-turn effect: hides an area from searchers (1 minute to cast) | 1 |
| no fight-turn effect: links an animal to come when called later | 1 |
| no fight-turn effect: makes plants bloom and fruit | 1 |
| no fight-turn effect: reshapes terrain over 10 seconds for 2d days, with no injury to those on it | 1 |
| no fight-turn effect: sets the gas mix and pressure under a dome over hours | 1 |
| source: Scream range not printed (Jet; Reduced Range x2) | 1 |
| source: effect only in the description (no hand translation; the 1 hour casting time is supported) | 1 |
| source: effect only in the description (no hand translation; the 2 hours casting time is supported) | 1 |
| source: effect only in the description (no hand translation; the 2 minutes casting time is supported) | 1 |
| source: effect only in the description (no hand translation; the 4 minutes casting time is supported) | 1 |
| source: effect only in the description (no hand translation; the 5 minutes casting time is supported) | 1 |
| source: spell range not stated | 1 |
| source: statblock states no attack (Brawling and Wrestling, no damage; it drowns victims) | 1 |
| source: statblock states no attack (Brawling-10 and basic damage, no attack line) | 1 |
| source: statblock states no attack (Brawling-13, no natural weapon) | 1 |
| source: statblock states no attack (Dehydrate-18 listed by spell name only) | 1 |
| source: statblock states no attack (Lightning-15 listed by spell name only) | 1 |
| source: statblock states no attack (Parry printed, no attack line) | 1 |
| source: statblock states no attack (a template: element slots chosen by the buyer) | 1 |
| source: statblock states no attack (a template: natural weapons come with the lenses) | 1 |
| source: statblock states no attack (an astral entity template) | 1 |
| source: statblock states no attack (basic Thrust and Swing only, no weapon; its Zombie spell is listed by name only) | 1 |
| source: statblock states no attack (its toxin harms only those who eat its meat) | 1 |
| source: statblock states no attack (sessile) | 1 |
| source: statblock states no attack (spells listed by college only) | 1 |
| source: statblock states no attack (spells listed by name only) | 1 |
| source: statblock states no attack (the monitor caste: no natural weapon or combat skill) | 1 |
| source: statblock states no attack (weapon skills only, weapons not given) | 1 |
| source: the animated object's abilities are left to the GM (no statblock to summon) | 1 |
| source: the animated plant's statistics are left to the GM (no statblock to summon) | 1 |
| statblock: attack without damage dice | 1 |

## Corpus-translator batch 1: armor materials, unreadable attack lines, verdicts

120 rows of the corpus-translator queue, read from their full text:

- 33 Low-Tech armor materials (Brigandine to Wood) translate to an `initial`
  `dr` modifier at the row's DR. The row prices a material; the buyer picks
  coverage and the engine has no GURPS hit locations, so the DR applies to
  every strike as for a full suit (listed under omitted, with blunt trauma
  for flexible DR marked `*`).
- 10 creature statblocks whose attack line the parser cannot read fight now
  (`translations.CREATURES`, applied by `statblock.creature_card(hand=...)`):
  Bat, Piranha, Corpse Rat, Cipher Scarab, Slasher Fish, Spoiler, Wing Mouth,
  Sylph, Clatternorn (5d cr battering, Brawling-8, DR 5) and Hellsharks (its
  trait-list natural weapons, which a misread trait line hid). Fixed "1 hp"
  damage is the profile `1d1`.
- 77 rows carry a named verdict (`translations.VERDICTS`): a no-combat
  verdict (`no fight-turn effect: ...`) for spells with no fight effect, a
  precise `needs primitive: ...` (aura on contact, affliction, binding,
  constriction, toxic or fatigue damage, defensive spines, fright check,
  attacker skill modifier, ...), or `source: statblock states no attack` for
  statblocks and templates that print no attack.

## Wave 4: blocking spells and area rains

The `gurps_spell` count rose from 41 to 55 rows (corpus_coverage, wave 4):

- Blocking spells (p. B241): Blink, Blink Other, Phase, Phase Other, Deflect
  Missile, Catch Missile, Return Missile and Iron Arm. Each is a `before`
  rule whose spell roll cancels the attack about to land
  (`abilities.blocking_cancel`); `codex_gurps4.validate` accepts no other
  before rule.
- Armor (p. B253) now that DR modifiers exist: DR 1 to 5 for 2 energy a
  point, 60 turns.
- Area spells (p. B239), costed at base cost x radius in yards: Rain of
  Stones (3 seconds to cast), Rain of Ice Daggers, Hail (the damaging big
  hailstones only) and Tangle Growth (Dodge -2 on each occupant).
- Tree Bark Armor, pre-cast (DR 5).
- `build.SPELL_REASONS` names what each reviewed row that stays gapped still
  needs.

## Parity

`tests/test_codex_gurps4.py` runs both the Python reference and the Rust kernel on the same turn and requires identical logs and states. It covers all 40 translated rows, each held by the control hobgoblin against the evoker on two seeds; the effect kinds include `profile`, `mod`, `heal` and `native_check`. It also covers every one of the 365 creature cards, testing each card's first attack and its Extra Attack rule against the control hobgoblin. With `NATIVE_REQUIRED=1`, these suites must run:

    NATIVE_REQUIRED=1 python -m unittest tests.test_codex_gurps4

The tests do not need the export. If it is present (`CODEX_EXPORT`, or the default private path), every receipt is also checked against the export's text.

## Rebuilding

With the export at hand:

    python -m scripts.importers.codex_gurps4_lib.build --export <engine_data.json>
    python scripts/importers/codex_gurps4.py --verify <engine_data.json>    # 0 receipt problems

`build.py` reads the text, and writes only cards, rule templates, names, gap tags and digests. If a row's text changes, its digest changes too, and `--verify` reports the row.

## Sheet opt-in (pending PR #225)

PR #225 adds the `SHEET_KEYS` sheet opt-in table to `scripts/importers/__init__.py`. That PR has not merged, so this change does not edit that file. Once it merges, the one entry is:

    from . import codex_gurps4 as _codex_gurps4_mod

    def _codex_gurps4(name, raw, params):
        rules, receipt = _codex_gurps4_mod.compile_entry(raw["family"], name, **params)
        return rules, receipt, None

    SHEET_KEYS["gurps4_codex"] = (_codex_gurps4, {"family"}, False)

A sheet would then name `{"gurps4_codex": {"family": "gurps_spell", "name": "Major Healing", "level": 13, "energy": 3}}`.
