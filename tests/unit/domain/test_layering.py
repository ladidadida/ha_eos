from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[3] / "custom_components" / "ha_eos"
PURE = sorted([*(PACKAGE / "domain").glob("*.py"), PACKAGE / "const.py"])


def imports(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.append("." * node.level + (node.module or ""))
    return found


@pytest.mark.parametrize("path", PURE, ids=lambda p: p.name)
def test_domain_does_not_depend_on_home_assistant(path: Path) -> None:
    """The domain only uses the standard library, eos_client, const and itself."""
    for module in imports(path):
        assert not module.startswith("homeassistant"), module
        assert not module.startswith(("..bridge", "..entities", "..flows", "..frontend")), module
