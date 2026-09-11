"""Install a built wheel into a fresh venv and run pytest there against the installed copy.

usage: install_check.py WHEEL PYTEST_ARGS...
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    wheel, *pytest_args = sys.argv[1:]
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as d:
        venv = Path(d) / "venv"
        py_version = os.environ.get("PIPELINE_PYTHON", sys.executable)
        subprocess.run(["uv", "venv", "-q", "--python", py_version, str(venv)], check=True)
        py = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        subprocess.run(
            ["uv", "pip", "install", "-q", "--python", str(py), wheel,
             "pytest", "pytest-asyncio", "trustme", "psutil", "h2"],
            check=True,
        )
        subprocess.run(
            [str(py), "-c", "import hyperly; print('hyperly.__file__ =', hyperly.__file__)"], check=True
        )
        # run from the repo root so `tests` is importable, but the package comes from site-packages
        env = {**os.environ, "PYTHONPATH": str(root)}
        return subprocess.run([str(py), "-m", "pytest", "-q", "--durations=15", *pytest_args], cwd=root, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
