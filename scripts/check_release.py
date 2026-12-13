"""Check that the integration manifest matches a release tag ``vX.Y.Z``."""

from __future__ import annotations

import json
import sys
from pathlib import Path

MANIFEST = Path(__file__).parent.parent / "custom_components" / "ha_eos" / "manifest.json"


def check(tag: str) -> list[str]:
    if not tag.startswith("v"):
        return [f"Tag {tag!r} does not start with 'v'"]
    version = tag[1:]
    manifest = json.loads(MANIFEST.read_text())
    errors = []
    if manifest.get("version") != version:
        errors.append(f"manifest version is {manifest.get('version')!r}, expected {version!r}")
    if f"eos-client=={version}" not in manifest.get("requirements", []):
        errors.append(f"manifest requirements lack 'eos-client=={version}'")
    return errors


if __name__ == "__main__":
    problems = check(sys.argv[1])
    for problem in problems:
        print(problem, file=sys.stderr)
    sys.exit(1 if problems else 0)
