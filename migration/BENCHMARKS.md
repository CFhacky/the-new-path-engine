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

### Open before promotion

- Throughput is not comparable yet: native runs at 0.40–0.78 of Python. The owner has not set a promotion threshold.
- Memory is measured but has no recorded limit.
- Linux and Windows both run the check in CI. No other platform is listed as supported.
- Rollback and zero differences pass on these workloads only. The pit fight on the kernel turn is still a ratchet (`tests/test_native_pit.py`), so that path cannot be measured yet.
