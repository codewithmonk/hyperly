import sys
import sysconfig

import pytest


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="GIL build")
def test_gil_stays_disabled_after_import() -> None:
    import hyperly  # noqa: F401

    assert sys._is_gil_enabled() is False
