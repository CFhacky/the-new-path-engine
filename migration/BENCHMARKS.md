# Python pit baseline

Run python migration/benchmark.py --count 100 --repeats 3 from the root. See baseline.json for timings, endpoint digests, face counts and profiles. Linux x86-64, Python 3.12.16. Prepared sheets are reused. Repeated seeds measure timing variability.

| Profile | Median fights per second |
|---|---:|
| measured |39.25|
| open |152.92|
| bound |120.98|

The measured profile spends substantial time in deepcopy. Check mutable state isolation before reducing copies. Compare identical workloads, including trace settings, on the same machine. Report cold import latency separately. No Rust speedup has been measured.

## Release acceptance check (7 December 2026)

`python migration/release_check.py KERNEL [--count N] [--repeats N]` measures the release gates of [Roadmap](ROADMAP.md) step 7 with the existing workloads. It reports JSON and exits non-zero if any difference or rollback gate fails. The Windows job runs it at `--count 10 --repeats 2`, and a new `linux-release` job builds the kernel on Ubuntu and runs the same check.

- **Performance:** it runs pit fights per second with the Python scheduler and with the native scheduler (`kernel_bridge.native`) on the same seeds. It also replays the six committed control traces per second, once with `roster.step` and once with the kernel turn.
- **Differences:** the pit endpoint digests must match, and neither trace replay may diverge.
- **Memory:** it records the Python heap peak (`tracemalloc`) for one measured pit batch. It also records the kernel process's resident and peak memory after each batch in the same process, so growth across batches shows.
- **Rollback:** a hobgoblin duel recorded on the kernel turn must equal the Python recording and replay on the Python roster. A missing kernel executable must fail closed instead of falling back.
- **Platform:** it records the Python version, operating system and machine.

Windows 10 AMD64, Python 3.13.4, release kernel (1.88 MB), `--count 100 --repeats 3`:

| Workload | Python per second | Native per second | Native / Python | Endpoints |
|---|---:|---:|---:|---|
| measured pit | 13.47 | 5.32 | 0.395 | match |
| open pit | 61.88 | 37.61 | 0.608 | match |
| bound pit | 49.29 | 25.85 | 0.524 | match |
| control traces | 16.67 | 13.00 | 0.780 | no divergence |

- **Kernel memory:** the kernel's peak working set stayed between 3.83 and 3.92 MB across three 100-fight batches in one process, and resident memory stayed flat at 3.82 to 3.87 MB. The trace replays peaked at 5.9 MB. No growth across batches was observed.
- **Python heap:** the Python heap peak for 100 measured fights was 1.56 MB.
- **Rollback:** all three checks pass.

The native paths are slower than Python on every workload. Every combat decision crosses a JSON pipe to the kernel process, while Python still owns most of the turn. This machine's Python numbers are not comparable with the Linux baseline above (a different Python, operating system and machine).

### Where the kernel turn spends its time

`release_check.py` also steps every accepted turn of the six control traces directly, with retained dice. That is 64 turns, averaging 9.1 kB per request and 27.3 kB per reply. It times them three ways:

- with `roster.step`;
- with `kernel_bridge.turn`;
- by piping the same recorded requests into a fresh kernel process. This last run minus the process start, measured with no requests, is the kernel's own time.

On Windows (`--repeats 5`) the results were:

| Path | ms per turn |
|---|---:|
| Python `roster.step` | 1.30 |
| Kernel turn through `kernel_bridge` | 3.56 |
| Kernel alone | 2.37 |

So about two thirds of the native cost is inside the kernel process, and the rest is Python's encoding, decoding and key reordering. Timers were added to a scratch build that was not committed. They split one kernel turn as follows (medians, µs):

| Step | µs |
|---|---:|
| Parse and route the request (`dispatch`, then `turn::resolve` parses again and clones the state) | about 500 |
| `Turn::new` | 43 |
| The turn itself | 618 |
| Building the reply in `turn::run` | about 860 |
| Writing the reply | 125 |

The reply building costs more than the turn. `json!({"state": t.s, "log": log, "checkpoints": t.checkpoints, ...})` re-serializes every owned value, and each checkpoint copies the whole state, including the sheets it then removes. Moving the values into the reply map instead cut the kernel's run from 1.52 to 0.78 ms per turn in the scratch build. All 64 replies stayed identical. Those changes are in `native/src/turn.rs`, owned by the Milestone 2 kernel work, which made them on 7 December 2026: the reply now moves the state, checkpoints and transition counts into its map, each checkpoint copies the state without the sheets, tape and bundles instead of cloning and then removing them, and `turn::resolve` takes the request `dispatch` already parsed and moves the state and plan out of it instead of parsing the line again and cloning. Piping the same 64 recorded requests into release builds of both kernels (median of seven runs, process start subtracted): 2.25 ms per turn before, 1.25 ms after, and every reply byte-identical. The table above predates the change.

### After the reply fix (#143)

The same check on main after #143: Windows 10 AMD64, Python 3.13.4, `--count 100 --repeats 3`, 7 December 2026. Every endpoint matched, no replay diverged and rollback passed.

| Workload | Python | Native | Native / Python |
|---|---:|---:|---:|
| measured pit (fights/s) | 13.91 | 5.44 | 0.391 |
| open pit (fights/s) | 66.71 | 38.75 | 0.581 |
| bound pit (fights/s) | 49.32 | 26.48 | 0.537 |
| control-trace replays (traces/s) | 16.51 | 15.44 | 0.935 |
| kernel turn (ms per turn; ratio is Python ms / native ms) | 1.19 | 1.97 | 0.603 |
| kernel alone (ms per turn) | | 1.36 | |

- **Kernel turn:** the kernel's own time fell from 2.37 to 1.36 ms per turn, close to Python's 1.19 ms. Python's encoding, decoding and key reordering add another 0.6 ms per turn through `kernel_bridge.turn`. Replies are still 27.3 kB against 9.1 kB requests, because every checkpoint carries a full copy of the state.
- **Pit workloads:** the reply fix does not touch the pit workloads. They run on the native scheduler, not the kernel turn: a measured pit fight makes about 1,078 separate requests through `kernel_bridge._request`. Each round trip adds about 100 µs over Python's in-process call, and that is the 0.39× ratio. Closing that gap needs fewer, larger requests (moving the pit onto the kernel turn) or a cheaper transport. Both are in `kernel_bridge.py` and the kernel-turn ratchet, which belong to the Milestone 2 kernel work.

### Lean kernel-turn replies

`kernel_bridge.turn` now asks the kernel for checkpoints only while an `event_trace` capture is running (`"checkpoints": false` otherwise). It also stops the kernel from echoing the keys a turn never writes (`"echo_static": false` for the sheets, tape and bundles). The bridge encodes each state key once, sends the request, and decodes the static keys from that same text, so the returned state is still a fresh copy in Python's key order. On the 64 control-trace turns every state is byte-identical to `roster.step`, and logs match key for key. Windows, release kernel, `repeats=5`, 7 December 2026:

| Workload | Python | Native | Native / Python |
|---|---:|---:|---:|
| control-trace replays (traces/s) | 16.96 | 17.34 | 1.022 |
| kernel turn (ms per turn; ratio is Python ms / native ms) | 1.17 | 1.04 | 1.128 |

The replay gate passes, narrowly. Replays capture a trace, so they still receive checkpoints. The measured pit gate is unchanged, because the pit still runs on the native scheduler.

### The pit on the kernel turn

The measured pit used to run on the native scheduler: a Python turn whose every transition was a separate pipe round trip (about 1,078 per fight). It now runs every turn on the kernel (`pit.fight(kernel=True)`), and `release_check.py` measures that path. Four changes make it fast enough:

- **Seeded dice.** Without a retained tape, the kernel rolls the reference's `random.Random(f"{seed}/ability/{index}").randint(1, n)`. `native/src/pyrandom.rs` ports CPython's str seeding (the text and its SHA-512 digest as one big-endian integer, fed to `init_by_array`), MT19937 and `_randbelow`. Pit fights need no tape.
- **Kept sheets.** The compiled sheets are about 188 kB of a 193 kB pit state. `kernel_bridge.turn(shared_sheets=True)` sends them once with `"keep_sheets"` and names them afterwards with `"kept_sheets"`. The returned state shares the caller's sheets object. Another object that equals the bridge's private copy of the kept sheets is recognised, so a new fight's sheets are not sent again.
- **Shared reads in the kernel.** The turn holds the sheets as an `Rc<Value>` outside the mutable state, so reading a card, rule or form no longer clones it. Sheets that passed `check_sheet` are not checked again. `eligible` and `swing` read the unit in place instead of copying it.
- **Kernel key order.** `ordered=False` skips re-ordering the returned state into Python's key order. The pit feeds the state straight back in, and the two orders are equal as data.

On every seed tried (measured, open and bound, 20 seeds each), the kernel fight equals the Python fight in final state and turn logs (`tests/test_native_seeded.py`). Windows, release kernel, `--count 100 --repeats 3`, 7 December 2026:

| Workload | Python (fights/s) | Kernel turn (fights/s) | Native / Python |
|---|---:|---:|---:|
| measured pit | 13.85 | 19.26 | 1.391 |
| open pit | 67.18 | 70.39 | 1.048 |
| bound pit | 51.17 | 54.91 | 1.073 |

Endpoints match, and the kernel's peak working set is 7.0 MB. Open and bound fights last one to four turns, so the shared `roster.start` deep copy dominates both sides. The control-trace replay ratio moves between about 0.86× and 1.30× from run to run on the same build, so a single reading near 1.0 is noise. Piped kernel-only time for the 64 control turns is 1.15 ms per turn, against 1.24 ms before these changes.

### Owner release thresholds (ratified 7 December 2026)

The owner set the thresholds as "speed 1.0x, memory 32". The coordinating session relayed them on 7 December 2026.

- **Throughput:** native must reach at least 1.0× Python on the measured pit and on the control-trace replays.
- **Memory:** the kernel's peak working set must stay at or below 32 MB, with no growth across repeated batches.

`release_check.py` reports each threshold as a gate under `acceptance`, with its measured value and `passed`. For "no growth", resident memory after the last batch may exceed the first batch by at most 256 KiB in one kernel process. Repeated identical batches move by 8–64 KiB on Windows, and a leak of per-fight state over a batch would exceed that. The 256 KiB allowance is the engine's reading of "no growth", not an owner figure. `--require-acceptance` makes any failed gate fail the run, and is the promotion check. CI runs without it, so the gates are reported on every build but do not block unrelated work.

Windows, `--count 10 --repeats 3`, 7 December 2026:

| Gate | Threshold | Measured | Result |
|---|---|---:|---|
| Measured pit speed | ≥ 1.0× | 0.397× | **fail** |
| Control-trace replay speed | ≥ 1.0× | 0.763× | **fail** |
| Kernel peak working set | ≤ 32 MB | 5.65 MB | pass |
| Kernel memory growth | ≤ 256 KiB | 8–64 KiB | pass |

After #143, `--count 100 --repeats 3`: measured pit 0.391× (**fail**), control-trace replays 0.935× (**fail**), kernel peak 4.92 MB (pass), growth 16–32 KiB (pass).

### Kernel-order replays (all gates pass)

The replays were slower because of the bridge, not the kernel. About 40% of native replay time went to `kernel_bridge._like`, which reorders every captured checkpoint into Python's key order. `combat_log.replay` compares checkpoint changes with `divergence.difference`, which ignores key order. With `ordered=False`, `kernel_bridge.turn` now also leaves captured checkpoints in the kernel's order. Modifier records are the exception: they are still reordered, because `combat_log.mod_text` prints their keys in order. `release_check.py` replays with `replay_step`, the same path the pit uses: `kernel_bridge.turn(shared_sheets=True, ordered=False)`. Every committed trace replays on that path without divergence (`tests/test_native_seeded.py`).

Windows 10 AMD64, Python 3.13.4, release kernel, `--count 100 --repeats 3 --require-acceptance`, interleaved replay rounds, 7 December 2026, on main after #151:

| Gate | Threshold | Measured | Result |
|---|---|---:|---|
| Measured pit speed | ≥ 1.0× | 1.456× (13.96 → 20.33 fights/s) | pass |
| Control-trace replay speed | ≥ 1.0× | 1.226× median of 15 rounds (17.81 → 21.85 traces/s), rounds 1.148–1.300× | pass |
| Kernel peak working set | ≤ 32 MB | 6.67 MB | pass |
| Kernel memory growth | ≤ 256 KiB | 8–60 KiB | pass |

- The open and bound pits ran at 1.067× and 1.086×. All pit endpoints matched, and no replay diverged on either side.
- Rollback passed all three checks. The kernel turn stepped directly took 1.091 ms per turn, against Python's 1.194 ms.
- Two earlier runs, before #151, gave a measured pit of 1.441× and 1.338×, and replays of 1.208× (rounds 1.116–1.312×) and 1.207× (rounds 1.152–1.262×).
- Every replay round in all three runs was above 1.0×.
- Linux and Windows both run the check in CI. No other platform is listed as supported.
- Rollback and zero differences pass on these workloads only.

### Before this change

- The measured pit gate passed: 1.391× on the kernel turn above, and 1.269× in a separate 20-seed run.
- The control-trace replay gate failed narrowly. A single reading moved between about 0.86× and 1.30×, so `release_check.py` now times the replays in at least 15 interleaved rounds: Python and then the kernel, back to back, with garbage collection paused inside each timed run. The Python side runs outside the kernel context, because inside it `roster.step` sends its scheduler transitions to the kernel too. The gate uses the median of the per-round ratios, and `spread` reports the lowest and highest round.
  - Four runs on Windows (7 December 2026, after #149) gave medians of 0.977×, 0.975×, 0.994× and 0.965×. Single rounds ranged from 0.863× to 1.131×.
  - Over the same runs, the old single-ratio method read between 0.913× and 0.995×.
  - So the earlier 1.022× reading was within the noise, and the replays ran about 2–3% slower on the kernel turn than in Python.
