import os
import sys

import pytest
from hyperly import Client, HyperlyError

from tests.support.server import TestServer


@pytest.mark.skipif(sys.platform == "win32", reason="no fork on Windows")
def test_forked_child_gets_hyperly_error(server: TestServer) -> None:
    c = Client()
    c.get(server.url("/warm"))  # make sure the runtime exists before forking
    pid = os.fork()  # type: ignore[attr-defined,unused-ignore]  # no fork on Windows
    if pid == 0:
        try:
            c.get(server.url("/child"))
            code = 1
        except HyperlyError:
            code = 0
        os._exit(code)
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 0
