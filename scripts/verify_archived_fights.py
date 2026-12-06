"""Read-only historical verification. Use the checkouts documented in PRECEDENTS.md."""

import argparse
import base64
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
import subprocess
import sys

JOURNAL_SHA = "e1e875a03a8f7ac7d98b96b739efb380c3fcc0655f82213a7cecc6a4584ac310"


def verify_bankai(path):
    raw = gzip.decompress(base64.b64decode(path.read_bytes()))
    if hashlib.sha256(raw).hexdigest() != JOURNAL_SHA:
        raise ValueError("Bankai journal digest mismatch")
    rows = [json.loads(line) for line in raw.splitlines()]
    kinds = Counter(row["record_type"] for row in rows)
    for row in rows:
        if row["record_type"] == "die" and not 1 <= row["raw"] <= row["sides"]:
            raise ValueError("invalid retained die")
    return dict(
        kind="journal integrity and recorded endpoint",
        sha256=JOURNAL_SHA,
        bytes=len(raw),
        records=kinds,
        endpoint=rows[-1]["result"]["state_after"],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bankai", type=Path)
    p.add_argument("--dragon-checkout", type=Path)
    args = p.parse_args()
    if not (args.bankai or args.dragon_checkout):
        p.error("supply at least one archive")
    if args.bankai:
        print(json.dumps(verify_bankai(args.bankai), indent=2))
    if args.dragon_checkout:
        dragon = args.dragon_checkout.resolve() / "projects/in-progress/arik-force-dragon"
        for root in (dragon, dragon / "intervention"):
            subprocess.run([sys.executable, "run_record.py", "replay"], cwd=root, check=True)


if __name__ == "__main__":
    main()
