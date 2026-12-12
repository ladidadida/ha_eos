from __future__ import annotations

import eos_client


def test_version_is_set() -> None:
    assert eos_client.__version__
