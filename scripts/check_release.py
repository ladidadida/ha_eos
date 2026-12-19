"""Check that the integration manifest matches a release tag ``vX.Y.Z`` or beta tag ``vX.Y.ZbN``.

A release publishes ``eos-client`` with the same version to PyPI. A beta is a GitHub pre-release
that carries its own ``eos-client`` wheel; the manifest pins that wheel by URL.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
MANIFEST = ROOT / "custom_components" / "ha_eos" / "manifest.json"
REPO = "https://github.com/ladidadida/ha_eos"
TAG = re.compile(r"^v(\d+\.\d+\.\d+)(b\d+)?$")


def is_beta(tag: str) -> bool:
    match = TAG.match(tag)
    return bool(match and match.group(2))


def requirement(version: str, beta: bool) -> str:
    if not beta:
        return f"eos-client=={version}"
    wheel = f"eos_client-{version}-py3-none-any.whl"
    return f"eos-client @ {REPO}/releases/download/v{version}/{wheel}"


def check(tag: str, manifest: dict | None = None) -> list[str]:
    if not TAG.match(tag):
        return [f"Tag {tag!r} is neither vX.Y.Z nor vX.Y.ZbN"]
    version = tag[1:]
    manifest = manifest if manifest is not None else json.loads(MANIFEST.read_text())
    errors = []
    if manifest.get("version") != version:
        errors.append(f"manifest version is {manifest.get('version')!r}, expected {version!r}")
    expected = requirement(version, is_beta(tag))
    if expected not in manifest.get("requirements", []):
        errors.append(f"manifest requirements lack {expected!r}")
    return errors


if __name__ == "__main__":
    problems = check(sys.argv[1])
    for problem in problems:
        print(problem, file=sys.stderr)
    sys.exit(1 if problems else 0)
