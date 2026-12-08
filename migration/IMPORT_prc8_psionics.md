# PRC8 psionics import

`scripts/importers/prc8_psionics.py` converts PRC8's psionic power scripts into engine rules. PRC8 is vendored in `vendor/prc8/` at upstream commit `0942a8bc1e1a329801bba28310e2b0af211a3c1a`. It covers the 3.5 Codex family `power` (409 rows from the Expanded Psionics Handbook and Complete Psionic). The converter reads only vendored code and data, checks each file against the SHA-256 in `vendor/prc8/UPSTREAM.json`, and uses no LLM or prose reading.

## What it reads

- **spells.2da.** A power is a row whose `ImpactScript` is a `psionics/psi_pow_*.nss` script: 200 scripts and 259 rows. The row gives the range letter (P, T, S, M or L, mapped to personal, touch and the 3.5 close, medium and long formulas) and the variants, such as Energy Ball's cold, electricity, fire and sonic rows. The row name comes from the TLK name entry. TLK descriptions are never read.
- **The script itself.** `prc8_psionics_lib/nwscript.py` parses NWScript to a syntax tree, and all 200 scripts parse. `prc8_psionics_lib/interp.py` runs `main()` for one concrete manifestation: manifester level, chosen row, augmentation uses and base save DC. Only the target's reactions are unknown: `PRCMySavingThrow`, `PRCMyResistPower`, the touch attacks and `GetIsImmune`. Each is a fork, and the interpreter replays the script down every combination and records what each path applies. PRC include code runs where it decides the numbers. For example, `EvaluateEnergy` (psi_inc_enrgypow.nss) sets the cold, electricity, fire and sonic damage per die, DC, penetration and save.
- **Two structured header fields** in the script's doc comment: `Level:` gives the legal power levels, and `Manifesting Time:` gives the action.

## Idiom mappings (code, not per-power rules)

| Script idiom | Engine |
|---|---|
| `MetaPsionicsDamage(manif, S, N, bonus, perDie)` | dice `NdS+K`, K = bonus + N × perDie |
| `EffectDamage(x, DAMAGE_TYPE_FIRE/COLD/ACID/ELECTRICAL/SONIC)` | `energy` of that kind |
| `DAMAGE_TYPE_MAGICAL` | `energy` kind `untyped` (no resistance applies) |
| `DAMAGE_TYPE_PIERCING/SLASHING/BLUDGEONING` | `energy` kind `physical` (armor DR applies), or a touch profile with no `damage_kind` |
| `PRCGetReflexAdjustedDamage`, or a saved path that halves the damage | `save` + `half` (Reflex keeps Evasion) |
| saved path applies nothing | save negates |
| `PRCMyResistPower(.., nPen)` | `sr` with `cl` = psionic penetration (manifester level, +2 for electricity) |
| `PRCDoRangedTouchAttack` + `ApplyTouchAttackDamage` | ranged touch `profile`, a ray (`ray_cl`) when PR applies |
| `PRCDoMeleeTouchAttack` | melee touch `profile` |
| `MyFirstObjectInShape(SHAPE_SPHERE, r, target location / caster)` | burst at range / centred on the manifester |
| `SHAPE_SPELLCONE` | `cone` |
| `GetIsImmune(.., IMMUNITY_TYPE_MIND_SPELLS)` gate, or a save of type `SAVING_THROW_TYPE_MIND_SPELLS` | effect `condition: mind_affecting` (checked against the target's `effect_immunities`) |
| `EffectACIncrease`, `AttackIncrease`, `SavingThrowIncrease`, `DamageIncrease(DAMAGE_BONUS_n)` with a duration | timed `mod` on the manifester, rounds = seconds / 6 |
| `EffectHeal` | `heal` on the living manifester |
| `PowerAugmentationProfile(generic, cost1, max1, ...)` | the `augment` param. Cost is 2 × power level − 1 plus each option's cost (psi_inc_psifunc.nss line 864, psi_inc_augment.nss), capped at the manifester level |

The interpreter assumes a fresh manifestation, the same fixed assumptions PRC's own defaults use:

- no metapsionics and no Twin, Chain, Split or Widen
- no held charge
- no wild surge or psionic focus feats
- no local state on the manifester
- no existing effects on the target

`DelayCommand` into a script function a round or more later is a later-round beat. Anything it applies is reported as a gap, not folded into the first round.

## Cast contract

This is the D35E spell contract, with a power point pool in place of a slot:

    "Mind Thrust": {"prc8_psionics": "Mind Thrust",
      "params": {"level": 7, "power_level": 1, "concentration": 10, "dc": 14, "augment": [4]}}

- `dc` is the base manifester DC (10 + power level + key ability modifier). The script adds its own augment and energy increments. With `augment: [4]`, Mind Thrust becomes 5d10, DC 16, 5 PP.
- `attack` is the touch attack bonus for touch powers.
- `variant` picks a spells.2da row, for example `"Energy Ball, Fire"`.
- `pool` names the pool, default `pp`. The sheet declares it under `pools`, for example `"pp": {"max": 31, "reset": "day"}`. abilities.py already supports any named pool, so no new primitive was needed.

`characters.py` does not yet expand `prc8_psionics` entries, because this branch may not edit shared files. Until the bridge lands, a sheet can do either of these:

- run `prc8_psionics.expand(sheet)`, or `python scripts/importers/prc8_psionics.py --compile NAME --params JSON`, and put the emitted rule into `abilities`
- add `casting(receipt)` to the compiled report's `castings` for provoking powers, as the test does

The bridge is a short loop in `abilities.validate` next to the `d35e` one.

Swift-action powers become `time: swift` rules with no attack of opportunity. Standard-action powers provoke as "cast a spell (1 action casting time)": manifesting is spell-equivalent under psionics-magic transparency.

## Verification

`tests/test_import_prc8_psionics.py`:

- parses all 200 scripts
- unit-tests the interpreter
- checks Mind Thrust's augmentation, Energy Ball's four energy variants, Energy Ray's PR and the cost cap
- requires every script either to convert or to name its gap
- compiles 61 casts onto the evoker control sheet and plays the first turn against the hobgoblin on the Python reference and the Rust kernel for three seeds. The casts are every converted power at its sample cast, every other energy variant, and an augmented cast where allowed. They cover 8 effect kinds: bolt, buff, burst, cone, heal, ray, save and touch. Logs and states are identical on both engines.

## Results

`python scripts/corpus_coverage.py`, family `35 / power` (409 rows):

| | before | after |
|---|---:|---:|
| executable (`prc8_psionics_converted`) | 0 | 24 |
| missing_full_text | 409 | 385 |

Converted Codex rows:

- Body Adjustment
- Breath of the Black Dragon
- Chameleon (skill modifier)
- Concussion Blast
- Crystal Shard
- Dissolving Touch
- Elf Sight (skill modifiers)
- Empty Mind
- Energy Ball
- Energy Burst
- Energy Cone
- Energy Missile (both books)
- Energy Ray
- Force Screen
- Inertial Armor
- Mental Barrier
- Mind Thrust
- Moment of Prescience, Psionic
- Precognition, Defensive
- Precognition, Offensive
- Recall Agony
- Thicken Skin
- Ultrablast

Two more scripts convert, but their Codex rows have OCR-damaged names ("Enerqy Wave") or a different name (Swarm of Crystals), so they do not bind. Names are matched exactly after case, punctuation, "armour"/"armor" and "X, Psionic"/"Psionic X" normalisation, and are never guessed.

Of the 200 scripts, 25 convert. Top gap reasons over the 385 unconverted Codex rows (counted before skill modifiers, less the 14 rows that had them as their gap):

| Gap | Rows |
|---|---:|
| source: no PRC8 power script (PRC8 does not implement the power, or the Codex name is OCR-damaged) | 222 |
| idiom: state kept in a local variable for other scripts (held-charge and monitor powers) | 11 |
| idiom: branch on call GetCanTeleport (teleport powers) | 7 |
| idiom: no effect applied to a creature (PP drain, object targeting) | 6 |
| idiom: branch on call GetRunningEvent (event-driven weapon powers) | 6 |
| needs primitive: condition immunity | 5 |
| needs primitive: energy resistance buff | 4 |
| needs primitive: persistent area | 4 |
| idiom: branch on local variable on target | 4 |
| idiom: branch on call PRCGetCreatureSize | 4 |
| idiom: branch on call GetCurrentHitPoints | 4 |

`EffectSkillIncrease`/`EffectSkillDecrease` now emit `skill.<name>` modifiers (`scripts/importers/_skill_ids.py`). Of the 14 rows they blocked, Chameleon and Elf Sight convert; the rest reach their next gap, such as the +1/−1 marker link (Bite of the Wolf, Escape Detection) refused as two modifiers to one statistic, and the NWN-only Lore and Persuade refused as `unknown skill`.

The next most common engine primitives are conditions: stun, daze, paralysis, confusion, fear, charm and shaken. After them come temporary hit points, damage reduction, speed, concealment, the line area (Energy Bolt's `SHAPE_SPELLCYLINDER`), and targeted debuffs, because a `mod` on the opponent has no range field. Each one is a single tag in `convert_all()`.
