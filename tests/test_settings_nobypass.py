"""No code outside settings/env.py reads the process's environment directly.

Every variable must go through a settings Program, so the setup page, its Test and the docs know
about it. The Temporal SDK's own reads (envconfig) are fine: they aren't in this repository.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"

# The environment readers, by module: reading, writing or expanding variables.
ENV_READERS: dict[str, set[str]] = {
    "os": {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"},
    "os.path": {"expandvars"},
    "posix": {"environ", "putenv", "unsetenv"},
    "nt": {"environ", "putenv", "unsetenv"},
}

# The files, from src/, allowed to use an env reader: the one that implements os_env().
MAY_READ_ENV = {"nexus_connector_teams/settings/env.py"}

SKIPPED_DIRS = {"generated", "__pycache__"}


def env_reads(source: str, rel: str) -> list[str]:
    """Each use of an env reader in source, as "rel:line: module.name"."""
    tree = ast.parse(source, rel)
    modules: dict[str, str] = {}  # local name → module it is bound to
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    modules[alias.asname] = alias.name
                else:
                    # `import os.path` binds os.
                    top = alias.name.split(".")[0]
                    modules[top] = top
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                if alias.name in ENV_READERS.get(node.module, set()):
                    found.append((node.lineno, f"{rel}:{node.lineno}: from {node.module} import {alias.name}"))
                elif full in ENV_READERS:
                    modules[alias.asname or alias.name] = full
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        module = _dotted_module(node.value, modules)
        if module is not None and node.attr in ENV_READERS.get(module, set()):
            found.append((node.lineno, f"{rel}:{node.lineno}: {module}.{node.attr}"))
    return [read for _, read in sorted(found)]


def _dotted_module(node: ast.expr, modules: dict[str, str]) -> str | None:
    """The module node names, through the file's imports, such as "os" or "os.path", or None."""
    if isinstance(node, ast.Name):
        return modules.get(node.id)
    if isinstance(node, ast.Attribute):
        parent = _dotted_module(node.value, modules)
        return f"{parent}.{node.attr}" if parent is not None else None
    return None


def test_no_code_reads_the_environment_except_through_settings() -> None:
    bypasses: list[str] = []
    files = 0
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if SKIPPED_DIRS.intersection(path.relative_to(SRC).parts) or rel in MAY_READ_ENV:
            continue
        files += 1
        bypasses += env_reads(path.read_text(), rel)
    assert files > 5, "found the source files"
    assert bypasses == [], (
        "read the environment through nexus_connector_teams.settings (a Program, Variable, Family or "
        "settings.get on an Env), not directly"
    )


def test_env_reads_finds_every_form() -> None:
    source = "\n".join(
        [
            "import os",
            "import os as o",
            "import os.path",
            "from os import environ",
            "from os import getenv as g",
            "from os import path as p",
            "os.environ.get('A')",
            "os.getenv('B')",
            "o.environ['C']",
            "os.putenv('D', '1')",
            "os.path.expandvars('$E')",
            "p.expandvars('$F')",
            "os.getcwd()",  # not a reader
            "os.path.join('a', 'b')",  # not a reader
        ]
    )
    assert env_reads(source, "x.py") == [
        "x.py:4: from os import environ",
        "x.py:5: from os import getenv",
        "x.py:7: os.environ",
        "x.py:8: os.getenv",
        "x.py:9: os.environ",
        "x.py:10: os.putenv",
        "x.py:11: os.path.expandvars",
        "x.py:12: os.path.expandvars",
    ]
