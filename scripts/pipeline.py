"""One command: lint, build, install the wheel into a clean venv, test it there.

PIPELINE_INJECT_FAILURE=<step> makes that step fail (used to prove the pipeline can fail).
`--only STEP` runs a single step. Standard library only.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
# Interpreter the wheel is built for and tested on (e.g. "3.14t"); default: the running one.
TARGET = os.environ.get("PIPELINE_PYTHON")
if TARGET:
    TARGET = subprocess.run(["uv", "python", "find", TARGET], capture_output=True, text=True, check=True).stdout.strip()
    os.environ["PIPELINE_PYTHON"] = TARGET

# clippy, cargo test and the wheel build all use the release profile, so the heavy native
# dependencies (aws-lc) are compiled once instead of once per profile.
STEPS: list[tuple[str, list[str]]] = [
    ("lint-fmt", ["cargo", "fmt", "--check"]),
    ("lint-clippy", ["cargo", "clippy", "--release", "--", "-D", "warnings"]),
    ("lint-deny", ["cargo", "deny", "check"]),
    ("lint-ruff", [PY, "-m", "ruff", "check", "."]),
    ("lint-mypy", [PY, "-m", "mypy", "python", "tests"]),
    ("cargo-test", ["cargo", "test", "--release"]),
    ("build", [PY, "-m", "maturin", "build", "--release", "-i", TARGET or PY]),
    ("packaging", [PY, "scripts/install_check.py", "@WHEEL@", "tests/packaging"]),
    ("tests", [PY, "scripts/install_check.py", "@WHEEL@", "tests/unit", "tests/integration"]),
]


def wheel() -> str:
    wheels = sorted((ROOT / "target/wheels").glob("*.whl"), key=lambda p: p.stat().st_mtime)
    return str(wheels[-1]) if wheels else "NO_WHEEL"


def run(name: str, cmd: list[str]) -> bool:
    if os.environ.get("PIPELINE_INJECT_FAILURE") == name or (
        os.environ.get("PIPELINE_INJECT_FAILURE") == "lint" and name.startswith("lint")
    ):
        print(f"[inject] step '{name}' forced to fail")
        return False
    if name == "build":  # `uv sync` leaves an editable wheel (a .pth into the source tree) here
        for old in (ROOT / "target/wheels").glob("*.whl"):
            old.unlink()
    cmd = [wheel() if c == "@WHEEL@" else c for c in cmd]
    return subprocess.run(cmd, cwd=ROOT).returncode == 0


def main() -> int:
    only = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--only" else None
    results: list[tuple[str, bool, float]] = []
    for name, cmd in STEPS:
        if only and not name.startswith(only):
            continue
        t = time.monotonic()
        ok = run(name, cmd)
        results.append((name, ok, time.monotonic() - t))
        if not ok:
            break
    print("\nPipeline summary")
    for name, ok, secs in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name:<14} {secs:6.1f}s")
    failed = [n for n, ok, _ in results if not ok]
    if failed:
        print(f"Pipeline failed at step: {failed[0]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
