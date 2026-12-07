# Implementation order and release criteria

The [original milestone checklist](MILESTONE_CHECKLIST.md) records the acceptance gate. The active gate is Milestone 3 and Phase 4.

1. Baseline and scheduler. Preserve the Python fallback and run recorded Ready histories. Add Windows verification before distributing binaries.
2. Add strict dice tapes and first-divergence reporting. Reject wrong sides, invalid faces, premature exhaustion and leftovers. Compare state after each event.
3. Port defense and injury transitions. Test critical turn loss through the next own turn, limb thresholds, missing anatomy rerolls and overlapping conditions. Check expected values independently.
4. Compile Arik and Rilvyr from sourced sheets. Account for every feat, item, resource and conditional modifier. Prove each ability can fire when legal and fails correctly when ineligible.
5. Exercise disarm, Ready, stance changes, movement, perception and delayed effects. Run restrained and unrestricted policies. Report opportunities, selections, attempts, successes, costs and reasons for abstention. Include complete sample transcripts and uncertainty on win rates.
6. Recheck Retsu and dragons event by event. Test independent choices separately. Add ordinary, caster and summon controls to catch scenario-specific assumptions.
7. Benchmark release batches and memory. Promote only after unexplained differences reach zero, supported platforms pass and rollback is tested.
8. Extend 3.5 and GURPS import adapters to Pathfinder and further editions individually. Require source round trips, explicit unsupported fields and measured import-to-first-turn latency for each.

Keep the first divergent checkpoint, input, dice cursor and rule versions with every failure. Never tune to a desired winner.
