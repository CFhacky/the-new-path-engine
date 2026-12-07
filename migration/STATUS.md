# New Path Engine phase status

Checked through merged PR 29, d96d5be. The [original eight phases](ROADMAP.md) remain the acceptance criteria. No phase has all its release evidence recorded. The earliest open gate is Phase 1. Character completeness remains in Phase 4. PRs 24–29 concentrated on Phase 5.

| Phase | Verified work | Remaining acceptance evidence |
|---|---|---|
| 1. Baseline and scheduler | Python fallback, optional Rust scheduler, 200 transitions with restart, recorded Ready replay | Verify on Windows before binary distribution |
| 2. Dice and divergence | Strict tape errors and checkpoint comparisons work in scoped tests | Retain first divergent event, input, cursor and versions consistently across runners |
| 3. Defense and injury | Rust critical classification matched Python across 240 cases | Port remaining transitions, verify expiry, missing anatomy, overlapping conditions and independent expected values |
| 4. Complete character compilation | Both pit sheets run. Some feat, Monk and Warblade prerequisites and source receipts are checked | Reconcile every grant, item, conditional value and resource. Demonstrate legal and rejected use per feature. Neither sheet is certified complete |
| 5. Encounter behavior | Ready, disarm, movement, visibility, flight loss, defense and stun traces, paired policies | Finish coverage from Phase 4, publish full representative transcripts and uncertainty estimates across configurations |
| 6. Historical and independent fights | Retsu rounds 3–9 matched across schedulers. Additional Bankai and dragon checks used Python | Complete event parity, autonomous alternatives and ordinary, caster and summon controls |
| 7. Performance and release | Linux Python baseline recorded | Comparable release throughput, memory, platform checks, rollback and zero unexplained differences before promotion |
| 8. Sheet import across editions | Partial sheet compilation, source lookup and export checks | Real edition-specific round trips, unsupported-field reports and import-to-first-turn timing. Locate separately labelled 4e and Pathfinder material |

Python still runs most combat logic. Agreement between schedulers cannot identify rules both omit. The last local suite discovered 180 tests, passed 179 and skipped one private corpus check.

## Execution order

Work the earliest executable gap first. Record a specific blocker before advancing independent work. Update this table with evidence and remaining criteria on each pass. Keep the [implementation log](CONTINUATION.md) subordinate to this order. The next foundational checks are Windows execution and reusable first-divergence records. Keep the character audit tied to source evidence. Further policy comparisons can wait.

Baseline a5db6f3. Python remains the default. The optional Rust process handles turn scheduling, retained dice validation and critical classification. Python runs the surrounding simulation. No campaign changes.

* [Architecture](ARCHITECTURE.md) and [wire format](SCHEMA.md)
* [Using existing Engine and Codex transcriptions](SOURCES.md)
* [Module inventory](INVENTORY.md) and [coverage](MECHANICS_COVERAGE.md)
* [Decisions](DECISIONS.md) and [open rulings](GM_RULINGS_REQUIRED.md)
* [Validation](VALIDATION.md), [timings](BENCHMARKS.md) and [next work](ROADMAP.md)

Build with cargo build --locked --manifest-path native/Cargo.toml using Rust 1.85 or newer. In Python wrap the existing roster invocation in roster.clock.native(path_to_executable, "simulation"). Use one context per worker. Leaving the context restores Python. Windows executables end in .exe. No automatic fallback after a failed transition.

See [executable transcriptions](EXECUTABLE_TRANSCRIPTIONS.md) for the first seven mappings, source limits and test results.

[Current ability coverage, qualification rules and tactical trials](ABILITY_AND_TACTICS.md) · [Decision audit](DECISIONS_IN_PLAY.md)
