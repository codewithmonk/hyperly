import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_injected_failure_fails_and_names_the_step() -> None:
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts/pipeline.py"), "--only", "lint"],
        env={**os.environ, "PIPELINE_INJECT_FAILURE": "lint"},
        capture_output=True, text=True, cwd=ROOT,
    )
    assert r.returncode != 0
    assert "lint" in r.stdout + r.stderr
