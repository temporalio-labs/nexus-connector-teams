"""The setup page and the Outbound Connector build no client of their own: every HTTP client, MSAL
application and Teams SDK object comes from `teams.new_platform`, so the page's Test reaches
Microsoft the way the Outbound Connector does, with its settings, cloud and token path. A port of the Go connectors'
configui/ownclient_test.go."""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "nexus_connector_teams"

CLIENT_MAKERS: list[tuple[str, set[str] | None]] = [
    ("httpx", None),
    ("httpx2", None),
    ("requests", None),
    ("urllib3", None),
    ("aiohttp", None),
    ("http.client", None),
    ("urllib.request", {"urlopen", "Request", "build_opener", "OpenerDirector"}),
    ("msal", None),
    ("microsoft_teams", {"App", "ApiClient", "TokenManager", "AppTokenProvider", "Client"}),
]
"""What makes or is a client for the outside world, as (module, names): every name in the module
and its submodules if names is None, else those names in it or its submodules."""

CHECKED = sorted(p for p in (PACKAGE / "configui").glob("*.py")) + [PACKAGE / "worker.py"]


def forbidden(path: str) -> bool:
    for module, names in CLIENT_MAKERS:
        if path == module or path.startswith(module + "."):
            return names is None or path.rsplit(".", 1)[-1] in names
    return False


def client_makers_in(source: str, rel: str) -> list[str]:
    """Each use of a client maker in source, as "rel:line: module.Name"."""
    tree = ast.parse(source, rel)
    bound: dict[str, str] = {}  # local name → the dotted path it is bound to
    found: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]  # `import a.b` binds a
                    bound[top] = top
                if forbidden(alias.name):
                    found.add((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                path = f"{node.module}.{alias.name}"
                bound[alias.asname or alias.name] = path
                if forbidden(path):
                    found.add((node.lineno, path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name | ast.Attribute) and (path := _dotted(node, bound)) and forbidden(path):
            found.add((node.lineno, path))
    return [f"{rel}:{line}: {path}" for line, path in sorted(found)]


def _dotted(node: ast.expr, bound: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return bound.get(node.id)
    if isinstance(node, ast.Attribute) and (parent := _dotted(node.value, bound)):
        return f"{parent}.{node.attr}"
    return None


def test_configui_and_the_outbound_connector_make_no_client_of_their_own() -> None:
    assert len(CHECKED) > 5, "found the source files"
    found: list[str] = []
    for path in CHECKED:
        found += client_makers_in(path.read_text(), path.relative_to(PACKAGE).as_posix())
    assert found == [], "build Teams SDK objects with teams.new_platform, and make no HTTP client of your own"


def test_client_makers_in_finds_every_form() -> None:
    source = "\n".join(
        [
            "import httpx",
            "import msal as m",
            "import urllib.request",
            "from microsoft_teams.apps import App",
            "from microsoft_teams.api.clients.api_client import ApiClient as A",
            "from microsoft_teams.common.http.client_token import resolve_token",  # not a maker
            "import json",  # not a maker
            "httpx.AsyncClient()",
            "m.ConfidentialClientApplication('id')",
            "urllib.request.urlopen('x')",
            "App()",
            "A('u')",
            "json.dumps({})",
        ]
    )
    assert client_makers_in(source, "x.py") == [
        "x.py:1: httpx",
        "x.py:2: msal",
        "x.py:4: microsoft_teams.apps.App",
        "x.py:5: microsoft_teams.api.clients.api_client.ApiClient",
        "x.py:8: httpx",
        "x.py:8: httpx.AsyncClient",
        "x.py:9: msal",
        "x.py:9: msal.ConfidentialClientApplication",
        "x.py:10: urllib.request.urlopen",
        "x.py:11: microsoft_teams.apps.App",
        "x.py:12: microsoft_teams.api.clients.api_client.ApiClient",
    ]
