# New Path Engine phase status

**Phases 1–3 verified for the current paired runners. Phase 4 active. Phases 5–8 have partial work.** The [original eight phases](ROADMAP.md) remain the acceptance criteria. The character work in Phase 4 is incomplete. PRs 24–29 concentrated on Phase 5. No full-character win rate or release is certified.

| Phase | Verified work | Remaining acceptance evidence |
|---|---|---|
| 1. Baseline and scheduler | Python fallback, optional Rust scheduler, 200 transitions with restart, recorded Ready replay | Passed [Windows verification](https://github.com/CFhacky/the-new-path-engine/actions/runs/47731627162) in PR 31. No binaries distributed |
| 2. Dice and divergence | Strict tapes, event snapshots, exact cursors and failure evidence. Injected mismatch and exception tests pass | Apply the same checks when adding Phase 6 runners. Coverage ends at emitted events and turn boundaries |
| 3. Defense and injury | Native defense selection, contests, packet application, anatomy rerolls, limb changes and critical expiry. Independent boundary tests plus 240 classification comparisons | Verified for scoped transitions. Python still constructs packets and orchestrates combat |
| 4. Complete character compilation | [Measured inventory](CHARACTER_INVENTORY.md) covers 80 rules and 33 feat checks. Power Attack, Combat Expertise, Cleave and Great Cleave run in the roster. Quick Draw, Improved Unarmed Strike and Improved Grapple use passing receipts for their declared action effects. Precise Shot removes the sourced four-point penalty on a constructed declared profile. [Resource reset audit](RESOURCE_RESETS.md) verifies four Arik clocks, keeps 15 Arik/Rilvyr cadences unresolved rather than treating them as manual resets, and round-trips external balances through sheet recompilation. [Equipment-transition provenance](EQUIPMENT_TRANSITIONS.md) independently binds Narrow Measure and Tempest ownership, draw timing and stow timing, carries those receipts in live events, and supports an explicit sourced free drop with spatial recovery. [Carried-item state](CARRIED_ITEMS.md) records the Luck Blade at the belt with two protected Wishes, sources Good Fortune's daily cadence, and records the worn Cloak plus four carried anchors without creating forms or activations. [Opportunity resolution](OPPORTUNITY_ATTACKS.md) covers ordinary movement, withdrawal, basic Tumble, standing, recovery, sheathing, pure unarmed/grapple-start actions, declared ranged attacks and Rilvyr’s three drow spell-like abilities. [210 configurations](PREPARATION_COVERAGE.md) with 420 reloads and controlled form cases tested. [Conditional defenses, equipment timing, dated corrections and CP](DATED_SHEETS.md) | Reconcile every grant, item, conditional value and resource. Demonstrate legal and rejected use per feature. Three declared Arik resource clocks still lack receipts; twelve other Arik pools and all three Rilvyr racial pools lack cadences. Other armor, integrated systems, stored property, ammunition and consumables remain item-by-item work. Arik’s Precise Shot profile binding is blocked on missing category evidence. Mixed attacks, character Tumble totals, occupied-square Tumble, ordinary spellcasting and both complete sheets remain open |
| 5. Encounter behavior | Ready, disarm, movement, visibility, flight loss, defense and stun traces, paired policies | Finish coverage from Phase 4, publish full representative transcripts and uncertainty estimates across configurations |
| 6. Historical and independent fights | Retsu rounds 3–9 matched across schedulers. Additional Bankai and dragon checks used Python | Complete event parity, autonomous alternatives and ordinary, caster and summon controls |
| 7. Performance and release | Linux Python baseline recorded | Comparable release throughput, memory, platform checks, rollback and zero unexplained differences before promotion |
| 8. Sheet import across editions | Partial sheet compilation, source lookup and export checks | Real edition-specific round trips, unsupported-field reports and import-to-first-turn timing. Locate separately labelled 4e and Pathfinder material |

Python still runs most combat logic. Agreement between schedulers cannot identify rules both omit. The latest local suite discovered 235 tests, passed 232 and skipped the private corpus check plus two native-kernel checks because this runner has no Rust toolchain. The reference audit resolved 18,352 rows with zero errors. The measured adaptive-both regression remains 125–125 on seeds 5000–5249; that is only a scoped regression, not a certified win rate.

## Execution order

Work the earliest executable gap first. Record a specific blocker before advancing independent work. Update this table with evidence and remaining criteria on each pass. Keep the [implementation log](CONTINUATION.md) subordinate to this order. Continue searching pinned sources for Arik’s ranged categories without inferring them. The declared `ki`, `return` and `sovereign` cadences have no attachable repository receipt. Narrow Measure and Tempest ownership/timing plus deliberate drop/recovery are reconciled. Luck Blade, Cloak and anchor possession are now sourced without granting activations. Next continue item-by-item reconciliation from the dated sheet, beginning with default armor pieces versus integrated systems, and keep alternate Stride equipment explicitly out of the default loadout. Keep Rilvyr's racial cadence blocker, mixed attacks and missing Tumble totals explicit. Further policy comparisons can wait.

Baseline a5db6f3. Python remains the default. The optional Rust process handles turn scheduling, retained dice validation and critical classification. Python runs the surrounding simulation. No campaign changes.

* [Architecture](ARCHITECTURE.md) and [wire format](SCHEMA.md)
* [Using existing Engine and Codex transcriptions](SOURCES.md)
* [Module inventory](INVENTORY.md) and [coverage](MECHANICS_COVERAGE.md)
* [Decisions](DECISIONS.md) and [open rulings](GM_RULINGS_REQUIRED.md)
* [Validation](VALIDATION.md), [timings](BENCHMARKS.md) and [next work](ROADMAP.md)

Build with cargo build --locked --manifest-path native/Cargo.toml using Rust 1.85 or newer. In Python wrap the existing roster invocation in roster.clock.native(path_to_executable, "simulation"). Use one context per worker. Leaving the context restores Python. Windows executables end in .exe. No automatic fallback after a failed transition.

See [executable transcriptions](EXECUTABLE_TRANSCRIPTIONS.md) for the first seven mappings, source limits and test results.

[Current ability coverage, qualification rules and tactical trials](ABILITY_AND_TACTICS.md) · [Decision audit](DECISIONS_IN_PLAY.md)
