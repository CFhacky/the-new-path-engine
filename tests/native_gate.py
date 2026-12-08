"""Whether the native kernel tests run, and the kernel build they share.

The native suites skip when no Rust toolchain is on PATH. A CI job that must
exercise the kernel sets ``NATIVE_REQUIRED=1``: the native suites then run and
fail at the build with a named error instead of reporting skipped.
"""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = os.environ.get("NATIVE_REQUIRED") == "1"
# Truthy when the native tests should run (skipUnless(NATIVE, ...)).
NATIVE = shutil.which("cargo") or REQUIRED


def cargo(*args):
    """Run ``cargo build --locked`` (plus ``args``) in native/."""
    if not shutil.which("cargo"):
        raise RuntimeError("NATIVE_REQUIRED=1 but cargo is not on PATH: the native kernel cannot be built")
    subprocess.run(["cargo", "build", "--locked", *args], cwd=ROOT / "native", check=True)


def kernel(release=False):
    """Build the kernel and return its executable."""
    cargo(*(["--release"] if release else []))
    name = "new-path-kernel.exe" if os.name == "nt" else "new-path-kernel"
    return ROOT / "native" / "target" / ("release" if release else "debug") / name
