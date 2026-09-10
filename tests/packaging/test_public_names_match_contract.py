import re
from pathlib import Path

import hyperly

CONTRACT = Path(__file__).resolve().parents[2] / "specs/001-walking-skeleton/contracts/python-api.md"


def test_all_matches_contract() -> None:
    if not CONTRACT.exists():
        import pytest

        pytest.skip("contract file not available")
    block = CONTRACT.read_text().split("```python")[1].split("```")[0]
    names = set(re.findall(r"^class (\w+)", block, re.MULTILINE)) | {"__version__"}
    assert names <= set(hyperly.__all__)  # 002 adds names; the exact match returns in its last phase
