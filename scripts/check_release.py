"""Check that the integration manifest matches a release tag ``vX.Y.Z`` or beta tag ``vX.Y.ZbN``.

A release publishes ``eos-client`` with the same version. A beta is a GitHub pre-release only:
it pins the last published ``eos-client``, which must be on PyPI and unchanged since its tag.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).parent.parent
MANIFEST = ROOT / "custom_components" / "ha_eos" / "manifest.json"
CLIENT = "packages/eos-client"
TAG = re.compile(r"^v(\d+\.\d+\.\d+)(b\d+)?$")
PIN = re.compile(r"^eos-client==(\d+\.\d+\.\d+)$")


def client_changed_since(version: str) -> bool:
    result = subprocess.run(
        ["git", "diff", "--quiet", f"v{version}", "HEAD", "--", CLIENT], cwd=ROOT, check=False
    )
    if result.returncode > 1:
        raise RuntimeError(f"git diff against v{version} failed")
    return result.returncode == 1


def on_pypi(version: str) -> bool:
    url = f"https://pypi.org/pypi/eos-client/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=10):
            return True
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return False
        raise


def is_beta(tag: str) -> bool:
    match = TAG.match(tag)
    return bool(match and match.group(2))


def check(
    tag: str,
    manifest: dict | None = None,
    changed: Callable[[str], bool] = client_changed_since,
    published: Callable[[str], bool] = on_pypi,
) -> list[str]:
    if not (match := TAG.match(tag)):
        return [f"Tag {tag!r} is neither vX.Y.Z nor vX.Y.ZbN"]
    version = tag[1:]
    manifest = manifest if manifest is not None else json.loads(MANIFEST.read_text())
    errors = []
    if manifest.get("version") != version:
        errors.append(f"manifest version is {manifest.get('version')!r}, expected {version!r}")
    pins = [p for r in manifest.get("requirements", []) if (p := PIN.match(r))]
    if not match.group(2):
        if not any(p.group(1) == version for p in pins):
            errors.append(f"manifest requirements lack 'eos-client=={version}'")
        return errors
    if len(pins) != 1:
        return [*errors, "manifest requirements need exactly one 'eos-client==X.Y.Z'"]
    client = pins[0].group(1)
    if changed(client):
        errors.append(f"eos-client changed since v{client}: a beta cannot ship it, release instead")
    if not published(client):
        errors.append(f"eos-client {client} is not on PyPI")
    return errors


if __name__ == "__main__":
    problems = check(sys.argv[1])
    for problem in problems:
        print(problem, file=sys.stderr)
    sys.exit(1 if problems else 0)
