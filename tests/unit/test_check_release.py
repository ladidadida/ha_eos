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


def _check(tag: str, version: str, pin: str, changed: bool = False, published: bool = True):
    manifest = {"version": version, "requirements": [f"eos-client=={pin}"]}
    return check_release.check(
        tag, manifest, changed=lambda _: changed, published=lambda _: published
    )


def test_release_needs_matching_versions() -> None:
    assert _check("v0.2.5", "0.2.5", "0.2.5") == []
    assert len(_check("v0.2.5", "0.2.4", "0.2.4")) == 2


def test_beta_pins_the_published_client() -> None:
    assert _check("v0.2.5b1", "0.2.5b1", "0.2.4") == []
    assert check_release.is_beta("v0.2.5b1")
    assert not check_release.is_beta("v0.2.5")


@pytest.mark.parametrize(
    ("changed", "published", "problem"),
    [(True, True, "changed since"), (False, False, "not on PyPI")],
)
def test_beta_rejects_an_unusable_client(changed: bool, published: bool, problem: str) -> None:
    (error,) = _check("v0.2.5b1", "0.2.5b1", "0.2.4", changed, published)
    assert problem in error


@pytest.mark.parametrize("tag", ["0.2.5", "v0.2", "v0.2.5rc1", "v0.2.5-beta"])
def test_rejects_other_tags(tag: str) -> None:
    assert "neither" in _check(tag, "0.2.5", "0.2.5")[0]
