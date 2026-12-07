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

## Replay and critical migration

The expanded suite discovered 143 tests, passed 142 and skipped the same private corpus check. The release binary matched the full 230-face rehearsal with retained dice validation enabled. Both backends reject invalid values, wrong sizes, exhaustion and unused rolls at explicit tape closure. The critical comparison covers 240 combinations of anatomy, severity, packet and odd/even maximum HP. Python still applies expiry and handles missing anatomy rerolls.

Run python migration/compare_pits.py native/target/release/new-path-kernel to reproduce pit_parity.jsonl. Every returned state and turn log matched for seeds 0–99 in each profile. The shared Python controller and random generator remain common to both runs. Agreement checks migration fidelity. It cannot detect a shared omission.

| Profile | Arik wins | Rilvyr wins | Dodge successes / rolls | Extra Flurry attacks | Stunning Fist declarations |
|---|---:|---:|---:|---:|---:|
| measured |48|52|216/438|811|476|
| open |100|0|0/0|0|4|
| bound |100|0|5/7|0|48|

In measured bouts 111 extra Flurry attacks dealt damage. Of 476 stun declarations, 442 never triggered a save and Rilvyr passed all 34 saves. Quivering Palm was absent from this fixture. These are scoped regression runs. No result enters campaign history.
