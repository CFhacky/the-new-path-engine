# Shared encounter resolution

Authority is the [Talent Catalog, Parts VII–IX](https://app.notion.com/p/37ce821484b081d3ab92fb245a10f9a1). This incorporates the October critical amendment from the campaign vault's surface resolver. Existing played outcomes stand. No character sheet, policy or session record belongs in this repository.

## Running future fights

Use Python 3 and the standard library. Existing single-round inputs still work. For persistent effects, prefer the encounter runner. Supply the actual maximum HP when a participant starts injured.

Save the following synthetic example as input.json outside the repository.

```json
{
  "seed": 1701,
  "state": [
    {"name":"A","hp":29,"max_hp":40,"ac":17,"defense_value":12},
    {"name":"B","hp":34,"max_hp":34,"ac":18,"defense_value":11}
  ],
  "turns": [
    {"round_number":1,"attacker":{"name":"A","bab":6},"targets":["B"]},
    {"round_number":1,"attacker":{"name":"B","bab":5},"targets":["A"]}
  ]
}
```

```
python scripts/encounter.py input.json > result.json
python scripts/fused_round.py --selftest
python scripts/skill_check.py --selftest
python -m unittest discover -s tests -p "test_shared_encounter.py" -v
```

Both command lines run every turn on the shared roster and the Rust kernel turn (owner ruling, 8 December 2026). Each declared turn becomes a two-actor roster scene: the acting participant and the participant it strikes, whose unit records are the fused records below, and the declaration becomes the actor's strike profile (attack bonus plus iterative offsets, weapon dice and bonus, threat range, multiplier, one Deceptive Attack spend). They look for the release kernel (`cd native && cargo build --locked --release`) or the executable named by `NEW_PATH_KERNEL`, and fail closed when there is none: nothing falls back to Python. `--python` (`python=True`) is the explicit rollback to the Python roster resolver, which gives identical results.

The roster turn has no step for some fused_round declarations. They are refused with `kernel_bridge.Unsupported` and a named reason, never resolved another way: a stance other than Guarded, Strike Mighty Blow, Strike to Injure and Blood-Rite Fury, targeted strikes, `ignores_armor` weapons, strikes against several participants in one turn (Whirlwind with a strike per target), mixed Deceptive Attack spends, a Block defense, a mob whose morale test is due, a participant already down, an actor who is staggered (nonlethal damage equal to current hit points), and StrikeHooks. Inside a turn the roster's rules apply: an iterative routine stops once the struck participant is down, strike entries carry no iterative label, and the actor's record keeps no "Guarded" stance label. Each event keeps the fused round's fields and adds the roster log under `roster`. The open questions are in [GM_RULINGS_REQUIRED.md](migration/GM_RULINGS_REQUIRED.md#legacy-combat-runners-on-the-roster-8-december-2026).

For continuation retain result.state, result.seed and result.offset, add a new turns array and run again. Each invocation returns just its own events. Archive them separately. Each event records the die size and result in consumption order. A missing seed is generated and returned. Splitting an identical sequence at a turn boundary preserves the dice. Keep the same Python and engine versions for replay. Seeds recorded before the roster runner (8 December 2026) do not reproduce: each turn now seeds a roster scene from the first 48 bits of SHA-256 over `"{seed}/{index}"`, where the earlier encounter.py drew from `random.Random("{seed}/{index}")` and `fused_round.py --seed N` from `seeded(N)`. `--python` is the roster rollback, not the earlier stream. To replay or resume an archive recorded before then, run the encounter.py and fused_round.py of the commit it was recorded at; do not continue it on this runner. The runner processes the submitted turns in order. Supply only legal turns and stop at the scenario endpoint. For live decisions, submit one turn at a time.

For a single round use fused_round.py with --json, optionally --seed, --json-output and --python. It runs as one roster turn (`encounter.resolve_round`); `--selftest` still demonstrates the module's own reference `resolve_round`. Carry the matching defender into attacker_state when that participant acts. Carry returned attacker_state back into the roster too. Omitting state starts fresh. A single-round seed restarts its stream each invocation. Combat and skill modules also expose scoped seeded(seed) and using_dice(callable) contexts. Without overrides standalone dice still use secrets.

## What persists

* Starting maximum HP, current HP, stance price, disabled limb categories, anatomical exclusions, immunity and critical expiry travel with each participant. A skipped turn is explicitly logged. Suppression survives through the end of the affected own turn. Low-level reaction code must bracket the actor with begin_own_turn and end_own_turn so a new interruption schedules the next turn correctly.
* Absent head or neck results reroll with a history. No Brain is distinct. A severity 5–6 central result suspends the turn and active defenses. A limb never removes the turn. Its single packet must reach half maximum HP rounded up. The sheet or caller must enforce movement, equipment changes and which limbs a declared action needs. The engine cannot infer those from a numeric profile.
* Serious results carry no invented automatic bleed. Lethal outcomes, omitted anatomy beyond the supported flags, mortality decisions, morale follow-through and other narrative effects remain referee work. Do not infer a complete life-state machine from HP alone.

## Extension API

resolve_strike accepts an optional fifth argument, StrikeHooks. The reference fused_round.resolve_round accepts hooks as a keyword; encounter.resolve_encounter refuses them, because the roster turn cannot call Python code. For a heterogeneous fight supply a factory taking (attacker, defender, strike) and returning hooks or None. Hooks are trusted Python code, never executed from JSON.

* before(roll, temporary_target) returns the final roll and can adjust temporary AC. The original roll is logged. confirm adds a confirmation modifier.
* phase_miss() can cancel a chassis hit. rating() optionally replaces the current defense rating for this check only. Include any applicable stance modifier in a replacement. Deceptive and multiple-opponent adjustments still apply.
* damage(total, rolls) returns the revised pre-DR total and base dice, or (None, rolls) to cancel. Keep base dice separate from riders for Fury. Set fury=False for effects ineligible for it.
* The encounter driver owns callbacks' private resources, their persistence and legal triggers. Use the provided dice stream for reproducibility. Serialise any extra state beside the roster. Do not record character-specific choices as universal rules.

Neither the encounter runner nor a successful regression proves every possible activation is supported. Initiative choices, movement geometry, legal preparation, resource expenditure, interruption priority, fallback choices, surrender and victory conditions require a caller or referee. Existing standalone copies must be updated or pointed at these scripts.
