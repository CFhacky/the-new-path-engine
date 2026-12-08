# PRC8 other systems import

`scripts/importers/prc8_othersystems.py` converts five PRC8 subsystems into engine rules: shadow mysteries, truename utterances, warlock and dragon invocations, incarnum soulmelds and binding vestiges. It reads the vendored PRC8 tree (`vendor/prc8/nwn/nwnprc/trunk`, upstream commit `0942a8bc1e1a329801bba28310e2b0af211a3c1a`). Every file it reads is checked against the SHA-256 pinned in `vendor/prc8/UPSTREAM.json`. It does not read prose, and no LLM translates anything. Nothing in it is written for one entry.

## How it works

1. **Catalog** (`prc8_othersystems_lib/catalog.py`). The game's own tables say which script implements which entry:
   - `cls_myst_shdcst`/`cls_myst_shdsmt` for mysteries
   - `cls_true_utter` for utterances
   - `cls_inv_warlok`/`cls_inv_dfa`/`cls_inv_drgshm` for invocations
   - `soulmelds` and `vestiges`

   Each row names a custom-TLK strref, which gives the display name, and a `spells.2da` row, whose `ImpactScript` is the NWScript file. Rows without a name after a named row are its sub-radial variants. Examples are Flesh Fails: Strength, Dexterity and Constitution, and an utterance's normal and reverse forms. A radial master that only opens the menu is dropped. Codex names are matched by normalised spelling. A short alias table covers spelling differences only: "Inertia Surge"/"Inertial Surge", "Fortify Armor"/"Fortify Armour", "Flood of Shadow"/"Flood of Shadows", "Dark Air or Water"/"Dark Air", "Summon Umbral Servant"/"Umbral Servant", "Magic Contraction"/"Magical Contraction" and "Gloves of the Poisoned Soul"/"Gloves of the Poisoned Hand". A vestige matches on its name without the epithet ("Amon, the Void Before the Altar").
2. **Parser** (`nss.py`). A lexer and recursive-descent parser for NWScript. It parses the script and every file it `#include`s, transitively, so the PRC helper functions and constants come from their own source.
3. **Symbolic trace** (`trace.py`, `world.py`). `main()` runs against a fixed world:
   - one caster and one target
   - explicit caster level, save DC, attack bonus and essentia
   - no metamagic, held charge, optional feats or local variables
   - target properties (race, feats, immunities, active effects) grant no exception, because those belong to the target's sheet
   - a vestige is bound with a good pact

   The trace evaluates arithmetic, struct fields, loops, `switch`, 2DA lookups (`Get2DACache` reads the vendored table) and calls into include functions. `Random(n) + 1` becomes a die, and a loop of them becomes a dice pool. NWScript built-ins with game meaning are fixed idioms:
   - `PRCDoMeleeTouchAttack`/`PRCDoRangedTouchAttack` are a touch attack
   - `PRCDoResistSpell` is an SR check
   - `PRCMySavingThrow` is a save
   - `PRCGetReflexAdjustedDamage` is Reflex half
   - `MyFirstObjectInShape` is an area
   - `RoundsToSeconds`, `TurnsToSeconds` and `HoursToSeconds` are durations
   - `DelayCommand` is a later round when the delay is six seconds or more. Shorter delays, including the distance/20 stagger, are visual only.

   Each `ApplyEffectToObject` is recorded with the checks that guard it. A branch whose condition cannot be decided runs both ways, and anything it applies is marked unresolved. Two merge idioms are recognised. An effect built in only one branch of a check keeps that check as its guard. `if (save) nDamage /= 2` becomes "half on a successful save".
4. **Idioms** (`idioms.py`). Applications map to the `scripts/abilities.py` vocabulary:

| Traced | Engine |
|---|---|
| `EffectDamage` under a touch attack | `profile` touch attack (ranged: `ranged`, `max_range`, `ray_cl` when SR applies) |
| `EffectDamage` otherwise | `energy` with `sr`/`cl`, `save`/`dc`, `half`, `radius`/`center`/`max_range` or `cone` |
| `DAMAGE_TYPE_FIRE/COLD/ACID/ELECTRICAL/SONIC/DIVINE`, B/P/S | fire, cold, acid, electricity, sonic, divine, physical |
| `DAMAGE_TYPE_MAGICAL` | `untyped` energy (no resistance applies); refused on a touch profile, whose `damage_kind` has no untyped |
| `EffectHeal` on the caster | `heal` |
| `EffectAC/Attack/SavingThrow/DamageIncrease` and `Decrease` | `mod` `ac`, `accuracy`, `fort`/`ref`/`will`, `bonus` |
| `EffectConcealment(n)` | `mod phase n` (the engine's percentage miss chance) |
| `RADIUS_SIZE_*`, `FeetToMeters(x)` | 5–30 ft by size, x ft |
| spells.2da `Range` S/M/L | close, medium, long (the 3.5 bands) |

   A modifier on a hostile target carries the guarding SR and save. A soulmeld or vestige becomes an `initial` rule of encounter-long modifiers, the way D35E feats do. PRC's 9999-second "until unbound" duration and permanent effects last the encounter. Other durations are counted in rounds. A target is hostile when spells.2da says so, or when the script rolls a touch attack, SR or a save against it. A friendly effect on the spell's target applies to the caster only when `TargetType` allows self-targeting. Otherwise it is the gap "buff on another creature". Several effects that would share one save or one SR roll are refused, because the engine rolls each effect separately.

Each active rule records a Concentration `casting` record, which the roster needs for a provoking use, as D35E spells do. Mysteries provoke as spells. Utterances and invocations provoke as spell-like abilities.

## Using a converted entry

A sheet embeds the compiled rule, and the actor carries the casting record:

    rule, receipt = compile_entry("utterance", "Defensive Edge", level=9,
                                  concentration=12, cost={"slot1": 1})
    sheet["abilities"]["Defensive Edge"] = rule
    actor["spells"]["Defensive Edge"] = receipt["casting"]

`variant=` picks a sub-radial, for example `"DefensiveEdge_Reverse"`. `essentia=` sets a soulmeld's invested essentia. The receipt names the script, its pinned SHA-256 and the PRC8 commit. A Codex row counts as converted when any variant converts at the sample parameters: caster level 10, DC 17, touch attack +8, essentia 1.

## Results

Before this converter, every row in these four families was `missing_full_text`: mystery 69, utterance 65, soulmeld 89, vestige 32. After it (`python scripts/corpus_coverage.py`), mystery is 2 converted and 67 missing, utterance 5 and 60, soulmeld 5 and 84, and vestige 0 and 32. In total 12 Codex rows became executable. The spell family is unchanged (572 `needs_adapter`, 1,264 `missing_full_text`). The Codex has no Complete Arcane rows. Its few spell rows that share an invocation's name (Wall of Gloom, Earthen Grasp, Caustic Mire and others) are printed spells from Spell Compendium or Complete Mage, so they are left to the spell converters.

The converted rows:
- **Mysteries:** Steel Shadows (+3 armour and +3 shield AC) and Dancing Shadows (50% concealment).
- **Utterances:** Defensive Edge (+1 AC, or −1 AC on a foe with SR), Knight's Puissance and its Greater form, Perceive the Unseen (reverse: 20% concealment) and Preternatural Clarity.
- **Soulmelds:** Ankheg Breastplate (AC 2 + essentia), Bloodwar Gauntlets, Enigma Helm, Gorgon Mask and Wormtail Belt.

The tables below come from `python -m scripts.importers.prc8_othersystems --markdown`. The test fails when they drift from the converter. A gap marked `source:` is a property of the PRC8 code, not a missing engine primitive. Examples are an entry PRC8 does not implement, or a script that only sets a flag that other scripts read. Every other gap names the missing primitive or idiom.

<!-- generated: python -m scripts.importers.prc8_othersystems --markdown -->
| Codex family | Rows | Executable before | Executable now | PRC8 entries | PRC8 entries converted |
|---|---:|---:|---:|---:|---:|
| mystery | 69 | 0 | 2 | 68 | 2 |
| soulmeld | 89 | 0 | 24 | 93 | 25 |
| utterance | 65 | 0 | 7 | 62 | 7 |
| vestige | 32 | 0 | 3 | 40 | 3 |
| (invocations, no Codex rows) | 0 | 0 | 0 | 109 | 2 |

First gap of each Codex row that does not convert:

| Gap | Rows |
|---|---:|
| grants an activated ability (separate script) | 31 |
| source: effect implemented in other scripts (state flag or feat) | 25 |
| source: no PRC8 entry of this name | 20 |
| persistent area effect | 14 |
| source: script applies no combat effect | 12 |
| energy resistance | 11 |
| grants a feat | 10 |
| fast healing | 6 |
| immunity | 5 |
| senses | 5 |
| ability score modifier | 4 |
| modifier against one creature type | 4 |
| unmodelled call DestroyObject | 4 |
| unmodelled call RemoveItemProperty | 4 |
| condition knocked prone | 3 |
| effect placed at a location | 3 |
| item property AttackBonus | 3 |
| item property NoDamage | 3 |
| temporary hit points | 3 |
| unknown skill AnimalEmpathy | 3 |
| unmodelled call ExecuteScript | 3 |
| bonus feat ability | 2 |
| condition dominated | 2 |
| damage amount | 2 |
| haste | 2 |
| item property Darkvision | 2 |
| item property OnHitCastSpell | 2 |
| save modifier against one effect type | 2 |
| source: no PRC8 script for this entry | 2 |
| unresolved condition | 2 |
| untyped damage on a touch attack | 2 |
| other (23 reasons, one row each) | 23 |

Rows whose only gap is this one (adding it would make them executable):

| Sole gap | Rows |
|---|---:|
| source: effect implemented in other scripts (state flag or feat) | 27 |
| persistent area effect | 14 |
| grants an activated ability (separate script) | 12 |
| source: script applies no combat effect | 12 |
| energy resistance | 8 |
| fast healing | 6 |
| senses | 5 |
| ability score modifier | 4 |
| effect placed at a location | 3 |
| immunity | 3 |
| modifier against one creature type | 3 |
| temporary hit points | 3 |
| unknown skill AnimalEmpathy | 3 |
| bonus feat ability | 2 |
| condition dominated | 2 |
| condition knocked prone | 2 |
| grants a feat | 2 |
| haste | 2 |
| item property OnHitCastSpell | 2 |
| save modifier against one effect type | 2 |
| unmodelled call ExecuteScript | 2 |
| unmodelled call RemoveItemProperty | 2 |
| unresolved condition | 2 |
| other (18 reasons, one row each) | 18 |
<!-- end generated -->

What this says for engine work:
- **Skill modifier.** `EffectSkillIncrease`/`EffectSkillDecrease` now emit `skill.<name>` modifiers (`scripts/importers/_skill_ids.py` maps skills.2da rows and `SKILL_*` constants; `SKILL_ALL_SKILLS` is `skill.*`). 24 Codex rows that had it as their gap convert; the NWN-only skills (Animal Empathy, Persuade, Disable Trap, Lore) are refused as `unknown skill <label>`.
- **Persistent area effects.** These are the next biggest gap (14 rows): mysteries such as Black Fire and Carpet of Shadow, and utterances such as Fog from the Void.
- **Energy resistance and fast healing.** Each is a small primitive and the sole gap for 7 and 6 rows.

"Grants an activated ability (separate script)" covers vestiges and soulmelds. Their pact or meld grants a feat whose own spells.2da script is a separate activated ability, such as Amon's fire breath or Lifebond Vestments' heal. Converting a vestige would mean compiling a bundle: the pact modifiers plus every granted ability.

## Verification

`tests/test_import_prc8_othersystems.py`:

- checks every script the catalog uses against its pin
- checks the catalog chain on known entries
- unit-tests the trace (a `Random(6)+1` dice loop, save-halved damage, SR guards and undecidable branches)
- checks exact rules for Defensive Edge (normal and reverse) and Ankheg Breastplate at three essentia values
- checks the named gaps for five entries
- checks that every entry either converts and validates or names its gap
- checks the Codex binding
- compiles every converted rule, each variant, onto the evoker (active) or onto both control units (passive), and plays the first turn on the Python reference and on the Rust kernel for three seeds, requiring identical logs and states. That covers all 12 converted entries and their 15 converted variants: self modifiers to AC, accuracy, damage, saves and concealment, an enemy AC penalty with SR, and encounter-long soulmeld modifiers.

## Notes for other converters

- The NWScript tracer is generic. The PRC8 spell converter can reuse `nss.py`, `trace.py` and `world.py` with its own catalog. Every spell-family script here goes through the same `PRCMySavingThrow`/`PRCDoResistSpell`/`PRCGetReflexAdjustedDamage` idioms.
- Utterance scripts hold both forms. The script branches on `utter.nSpellId`, so trace each spells.2da row with its own spell id.
- PRC condition helpers (`EffectShaken`, `EffectSickened`, `EffectFatigue`) are include functions that build attack, save and skill penalties, so they trace into the same modifier idioms. They usually fail on the skill part.
