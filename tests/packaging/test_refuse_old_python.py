import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

WHEELS = sorted(Path(__file__).resolve().parents[2].glob("target/wheels/*.whl"))


@pytest.mark.skipif(shutil.which("uv") is None or not WHEELS, reason="needs uv and a built wheel")
def test_python_312_refuses_the_wheel() -> None:
    with tempfile.TemporaryDirectory() as d:
        venv = Path(d) / "v"
        made = subprocess.run(["uv", "venv", "-q", "--python", "3.12", str(venv)], capture_output=True)
        if made.returncode:
            pytest.skip("no Python 3.12 available")
        py = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        r = subprocess.run(
            ["uv", "pip", "install", "--python", str(py), str(WHEELS[-1])], capture_output=True, text=True
        )
        assert r.returncode != 0
        assert "Python>=3.13" in r.stderr or "Requires-Python" in r.stderr
        assert subprocess.run([str(py), "-c", "import hyperly"], capture_output=True).returncode != 0
