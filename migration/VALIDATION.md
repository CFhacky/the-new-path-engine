# Validation record

Run python -m unittest discover -s tests with Cargo on PATH. Local run discovered 140 tests, passed 139 and skipped one private corpus check. The scheduler comparison builds the locked binary, compares every return and checkpoint over 200 turns, restarts midway and checks rejected interrupts. Without Cargo this comparison skips.

Private historical checks against the baseline

| Fixture | Faces | Evidence |
|---|---:|---|
| Retsu rehearsal rounds 3–9 | 230 | Both schedulers returned identical complete parsed histories, including two interrupts and HP 270, −2, 270 |
| Bankai through round 36 | 1005 | Python historical endpoint 157, −23 including recovered rolls |
| Force dragon F002 | 371 | Python archive check and 18 shared strikes |
| Intervention 003 | 382 | Python archive check and 18 shared strikes |

Only the first row exercised Rust. Use compare_rehearsal.py with the private rehearsal directory and executable. See ../REPLAYS.md for archive constraints. Scripted histories test ordering and arithmetic. Autonomous tactics need separate counterfactual tests.
