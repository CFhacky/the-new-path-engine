"""Run one shard of the unittest suite: ``python tests/shard.py COUNT INDEX``.

Test files are sorted by size and dealt round-robin, so each of COUNT shards
gets a similar share; every file lands in exactly one shard.
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def files(count, index):
    every = sorted(HERE.glob("test_*.py"), key=lambda p: (-p.stat().st_size, p.name))
    return [p for i, p in enumerate(every) if i % count == index]


def main(argv):
    count, index = int(argv[0]), int(argv[1])
    # The repo root too, as "python -m unittest" from the root has it: a test
    # file that imports "scripts...." at its top must load whichever shard it
    # lands in (files change shard whenever one of them changes size).
    sys.path[:0] = [str(HERE), str(HERE.parent)]
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromName(p.stem) for p in files(count, index))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
