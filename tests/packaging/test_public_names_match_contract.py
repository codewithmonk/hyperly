import re
from pathlib import Path

import hyperly

CONTRACT = Path(__file__).resolve().parents[2] / "specs/002-core-client/contracts/python-api.md"


def test_all_matches_contract() -> None:
    if not CONTRACT.exists():
        import pytest

        pytest.skip("contract file not available")
    text = CONTRACT.read_text()
    classes = text.split("```python")[1].split("```")[0]
    tree = text.split("## Exceptions")[1].split("```text")[1].split("```")[0]
    names = set(re.findall(r"^class (\w+)", classes, re.MULTILINE)) | {"__version__"}
    names |= set(re.findall(r"^[│├└─ ]*(\w+Error|\w+Timeout|DeadlineExceeded)\b", tree, re.MULTILINE))
    assert sorted(hyperly.__all__) == sorted(names)
