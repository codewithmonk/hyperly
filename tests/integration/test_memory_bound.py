import subprocess
import sys

import pytest

from tests.support.server import Route, TestServer

SIZE = 48 * 1024 * 1024


@pytest.mark.skipif(sys.platform != "linux", reason="ru_maxrss units differ per platform")
def test_peak_memory_under_3x_body(server: TestServer) -> None:
    url = server.route("/m", Route(generated_size=SIZE))
    code = (
        "import resource, hyperly;"
        f"r = hyperly.Client().get({url!r}, max_body_size={SIZE});"
        "assert len(r.content) == %d;" % SIZE
        + "print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True)
    peak = int(out.stdout.strip()) * 1024
    assert peak < 3 * SIZE + 80 * 1024 * 1024  # 80 MiB baseline for the interpreter itself
