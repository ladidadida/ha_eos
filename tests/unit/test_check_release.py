from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "check_release", Path(__file__).parents[2] / "scripts" / "check_release.py"
)
assert _spec and _spec.loader
check_release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_release)

WHEEL = (
    "eos-client @ https://github.com/ladidadida/ha_eos/releases/download/v0.2.5b1/"
    "eos_client-0.2.5b1-py3-none-any.whl"
)


def _check(tag: str, version: str, requirement: str) -> list[str]:
    return check_release.check(tag, {"version": version, "requirements": [requirement]})


def test_release_needs_matching_versions() -> None:
    assert _check("v0.2.5", "0.2.5", "eos-client==0.2.5") == []
    assert len(_check("v0.2.5", "0.2.4", "eos-client==0.2.4")) == 2


def test_beta_pins_its_own_wheel() -> None:
    assert _check("v0.2.5b1", "0.2.5b1", WHEEL) == []
    assert check_release.is_beta("v0.2.5b1")
    assert not check_release.is_beta("v0.2.5")


@pytest.mark.parametrize("requirement", ["eos-client==0.2.4", WHEEL.replace("0.2.5b1", "0.2.5b2")])
def test_beta_rejects_another_client(requirement: str) -> None:
    (error,) = _check("v0.2.5b1", "0.2.5b1", requirement)
    assert "lack" in error


@pytest.mark.parametrize("tag", ["0.2.5", "v0.2", "v0.2.5rc1", "v0.2.5-beta"])
def test_rejects_other_tags(tag: str) -> None:
    assert "neither" in _check(tag, "0.2.5", "eos-client==0.2.5")[0]
