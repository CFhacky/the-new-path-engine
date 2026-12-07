# New Path engineering handoff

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
