"""SC-001: create, read, update and delete on a JSON API in at most 10 lines."""

import re
from pathlib import Path

from tests.support.server import Route, TestServer

DOC = Path(__file__).resolve().parents[2] / "specs/002-core-client/quickstart.md"


def test_quickstart_example(server: TestServer) -> None:
    code = re.search(r"```python\n(.*?)```", DOC.read_text(encoding="utf-8"), re.DOTALL).group(1)  # type: ignore[union-attr]
    lines = [line for line in code.splitlines() if line.strip()]
    assert len(lines) <= 10, lines
    kind = ("Content-Type", "application/json")
    for path in ("/api/items", "/api/items/7"):
        server.route(path, Route(headers=[kind], body=b'{"id": 7}'))
    exec(code.replace("http://127.0.0.1:8000", server.base_url), {})  # noqa: S102 - our own document
    assert [(r.method, r.path.split("?")[0]) for r in server.recorded] == [
        ("POST", "/api/items"), ("GET", "/api/items"), ("PATCH", "/api/items/7"), ("DELETE", "/api/items/7")
    ]
    assert all(r.get_all("accept") == ["application/json"] for r in server.recorded)
