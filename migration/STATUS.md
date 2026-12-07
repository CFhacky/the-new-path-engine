# New Path engineering handoff

## Visibility and interrupted actions

Use sheet transcription `Invisibility` or `Invisibility, Greater` with caster level in `params.level`. These recipes cover self only. Ordinary concealment ends on hostile action before resolution. Greater persists. True sight, outlining, expiry and loss of a readied target are tested. Pit pursuit respects loss of sight. Set roster state `preserve_concealment` to a list of actor IDs to suppress automatic actions that would reveal them. Explicit orders override it. Default reactions may reveal the actor.

The Arik fixture borrows the spell for testing only. Verify actual activation, concentration and duration separately before binding character powers. Next test timed flight expiry above ground and independent visibility sources. Keep outstanding work below open. Local checks passed 167 tests with one private corpus skip, 230 replay faces and 30 paired pit comparisons. These comparisons measure implementation agreement only.


See [continuing work and next tests](CONTINUATION.md) before starting a new implementation pass.

Baseline a5db6f3. Python remains the default. The optional Rust process handles turn scheduling, retained dice validation and critical classification. Python runs the surrounding simulation. No campaign changes.

* [Architecture](ARCHITECTURE.md) and [wire format](SCHEMA.md)
* [Using existing Engine and Codex transcriptions](SOURCES.md)
* [Module inventory](INVENTORY.md) and [coverage](MECHANICS_COVERAGE.md)
* [Decisions](DECISIONS.md) and [open rulings](GM_RULINGS_REQUIRED.md)
* [Validation](VALIDATION.md), [timings](BENCHMARKS.md) and [next work](ROADMAP.md)

Build with cargo build --locked --manifest-path native/Cargo.toml using Rust 1.85 or newer. In Python wrap the existing roster invocation in roster.clock.native(path_to_executable, "simulation"). Use one context per worker. Leaving the context restores Python. Windows executables end in .exe. No automatic fallback after a failed transition.

See [executable transcriptions](EXECUTABLE_TRANSCRIPTIONS.md) for the first seven mappings, source limits and test results.

[Current ability coverage, qualification rules and tactical trials](ABILITY_AND_TACTICS.md) · [Decision audit](DECISIONS_IN_PLAY.md)
