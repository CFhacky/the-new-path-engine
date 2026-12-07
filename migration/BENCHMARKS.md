# Python pit baseline

Run python migration/benchmark.py --count 100 --repeats 3 from the root. See baseline.json for timings, endpoint digests, face counts and profiles. Linux x86-64, Python 3.12.16. Prepared sheets are reused. Repeated seeds measure timing variability.

| Profile | Median fights per second |
|---|---:|
| measured |39.25|
| open |152.92|
| bound |120.98|

The measured profile spends substantial time in deepcopy. Check mutable state isolation before reducing copies. Compare identical workloads, including trace settings, on the same machine. Report cold import latency separately. No Rust speedup has been measured.
