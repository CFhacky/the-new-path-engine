# New Path engineering handoff

Baseline a5db6f3. Python remains the default. The first optional Rust component runs ordinary turns and Ready interrupts inside the roster runner. The pit still runs in Python. No campaign changes.

* [Architecture](ARCHITECTURE.md) and [wire format](SCHEMA.md)
* [Module inventory](INVENTORY.md) and [coverage](MECHANICS_COVERAGE.md)
* [Decisions](DECISIONS.md) and [open rulings](GM_RULINGS_REQUIRED.md)
* [Validation](VALIDATION.md), [timings](BENCHMARKS.md) and [next work](ROADMAP.md)

Build with cargo build --locked --manifest-path native/Cargo.toml using Rust 1.85 or newer. In Python wrap the existing roster invocation in roster.clock.native(path_to_executable, "simulation"). Use one context per worker. Leaving the context restores Python. Windows executables end in .exe. No automatic fallback after a failed transition.
