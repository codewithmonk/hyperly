import re
from pathlib import Path

import hyperly

CONTRACT = Path(__file__).resolve().parents[2] / "specs/003-cancellation/contracts/python-api.md"


def test_all_matches_contract() -> None:
    if not CONTRACT.exists():
        import pytest

        pytest.skip("contract file not available")
    text = CONTRACT.read_text(encoding="utf-8")  # Windows defaults to cp1252; the tree has box characters
    classes = text.split("```python")[1].split("```")[0]
    tree = text.split("## Exceptions")[1].split("```text")[1].split("```")[0]
    names = set(re.findall(r"^class (\w+)", classes, re.MULTILINE)) | {"__version__"}
    names |= set(re.findall(r"^[│├└─ ]*(\w+Error|\w+Timeout|DeadlineExceeded|RequestCancelled)\b", tree, re.MULTILINE))
    assert sorted(hyperly.__all__) == sorted(names)
