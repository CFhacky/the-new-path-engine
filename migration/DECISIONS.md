# Engineering decisions

Keep one production rules path during migration. Use Rust for small deterministic transitions with Python as a comparison implementation. Check both against independent expected outcomes because equivalent code can preserve a bug.

JSON lines simplify inspection and process isolation. Per-turn process communication costs time. Move whole batches across the boundary before assessing throughput. Consider PyO3 only after measuring serialization and Windows installation costs.

Preserve existing simulation seeds in Python. A future native generator needs a versioned algorithm and test vectors. Compare engines with identical recorded faces, checking die size, exhaustion and unused faces. Live play retains fresh rolls under AUTHORITY.md. Historical archives remain private.
