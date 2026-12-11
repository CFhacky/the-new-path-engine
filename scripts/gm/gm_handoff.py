"""Run the read-only Rust handoff validator. It never accesses a campaign journal."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def command():
    configured = os.environ.get("GM_HANDOFF_BIN")
    if configured:
        return [configured]
    cargo = shutil.which("cargo")
    if cargo is None:
        home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
        candidate = home / "bin" / ("cargo.exe" if os.name == "nt" else "cargo")
        if candidate.is_file():
            cargo = str(candidate)
    if not cargo:
        raise RuntimeError("Install Rust/Cargo or set GM_HANDOFF_BIN to a verified gm-handoff executable.")
    return [cargo, "run", "--quiet", "--locked", "--manifest-path", str(ROOT / "native/Cargo.toml"),
            "--bin", "gm-handoff", "--"]


def main():
    try:
        return subprocess.call([*command(), *sys.argv[1:]])
    except (OSError, RuntimeError) as err:
        print(err, file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

