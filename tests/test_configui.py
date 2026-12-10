"""The setup page's server: the settings JSON, external variables and the Temporal profile, the
Host and JSON checks, bad test requests, the Settings check matching startup line for line, the
Entra token check through the Teams SDK against MSAL faked at its network steps, secrets never
coming back, and the Temporal check against a dev server (e2e)."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import msal
import msal.authority
import pytest
import requests
from temporalio.envconfig import ClientConfigProfile
from temporalio.service import TLSConfig
from temporalio.testing import WorkflowEnvironment

from nexus_connector_teams.config import PROGRAM, Settings
from nexus_connector_teams.configui.connector import PAGE_TITLE, programs
from nexus_connector_teams.configui.program import Check, ConfigProgram
from nexus_connector_teams.configui.server import Response, Server, TestRequest, page_env, redact_all, redactions
from nexus_connector_teams.configui.temporal import profile_variables
from nexus_connector_teams.settings import INSTANCE_NAME_PATTERN, Family, Member, Program, Section

INDEX_HTML = Path(__file__).resolve().parent.parent / "src" / "nexus_connector_teams" / "configui" / "index.html"

# Nothing of the developer's own, and no Temporal profile file.
NO_CONFIG_FILE = {"TEMPORAL_CONFIG_FILE": "/nonexistent/temporal.toml"}
UNREACHABLE_TEMPORAL = "127.0.0.1:1"


def new_server(base: dict[str, str] | None = None) -> Server:
    return Server({**NO_CONFIG_FILE, **(base or {})}, programs(), PAGE_TITLE, temporal_timeout=2)


async def get(server: Server, path: str, host: str = "localhost:8090") -> Response:
    return await server.handle("GET", path, host, None, b"")


async def post(server: Server, body: str | bytes, content_type: str = "application/json") -> Response:
    data = body.encode() if isinstance(body, str) else body
    return await server.handle("POST", "/api/test", "localhost:8090", content_type, data)


async def post_test(server: Server, request: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    resp = await post(server, json.dumps(request))
    assert resp.status == 200, resp.body
    return resp.body.decode(), json.loads(resp.body)


def check_titled(result: dict[str, Any], title: str) -> dict[str, Any]:
    for c in result["checks"]:
        if c["title"] == title:
            return c
    raise AssertionError(f"no check {title!r} in {result['checks']}")


async def test_settings_json_lists_every_variable_and_never_a_secret() -> None:
    server = new_server(
        {
            "MICROSOFT_TENANT_ID": "tenant",
            "MICROSOFT_APP_ID": "app",
            "MICROSOFT_APP_PASSWORD": "app_password_never_sent",
            "TEMPORAL_API_KEY": "temporal_key_never_sent",
            "NEXUS_TASK_QUEUE": "",  # empty: shown as its default
            "CLOUD": "USGov",
            "HTTPS_PROXY": "http://user:proxy_pw_never_sent@proxy.example:8080",
            "http_proxy": "plain:alias%2Fpw_never_sent@proxy2.example:3128",  # HTTP_PROXY unset: urllib reads this
            "NO_PROXY": "upper.example",
            "no_proxy": "",  # set, though empty: urllib reads it and ignores NO_PROXY
            "CURL_CA_BUNDLE": "/etc/ca.pem",  # REQUESTS_CA_BUNDLE unset: requests reads this
        }
    )
    resp = await get(server, "/api/settings")
    assert resp.status == 200
    assert resp.content_type == "application/json"
    assert b"never_sent" not in resp.body

    page = json.loads(resp.body)
    assert list(page) == ["title", "programs", "values", "secretsSet", "external", "temporalProfile"]
    assert page["title"] == PAGE_TITLE
    [p] = page["programs"]
    assert list(p) == ["id", "name", "command", "sections", "testFields"]
    assert (p["id"], p["command"]) == ("outbound", "uv run nexus-connector-teams")
    assert p["testFields"] == [], "an array, never null: index.html iterates it"

    names = [v["name"] for s in p["sections"] for v in s["variables"]]
    assert names == [v.name for v in PROGRAM.variables()], "every variable in the settings list, in its order"
    assert [s["title"] for s in p["sections"]] == [
        "Microsoft Entra app and bot",
        "Nexus",
        "Temporal",
        "Network",
        "Logging",
    ]
    for s in p["sections"]:
        for v in s["variables"]:
            assert list(v) == ["name", "help", "default", "required", "secret", "external", "aliases"]
            assert v["help"], v["name"]
    assert p["sections"][0]["variables"][0]["aliases"] == [], "[], not null"
    assert [v["name"] for s in p["sections"] for v in s["variables"] if v["secret"]] == [
        "MICROSOFT_APP_PASSWORD",
        "TEMPORAL_API_KEY",
        "TEMPORAL_TLS_CLIENT_KEY_DATA",
    ]
    [meta] = p["sections"][2]["families"]
    assert (meta["prefix"], meta["instances"]) == ("TEMPORAL_GRPC_META_", [])

    assert page["values"] == {
        "MICROSOFT_TENANT_ID": "tenant",
        "MICROSOFT_APP_ID": "app",
        "CLOUD": "USGov",
        "TEMPORAL_CONFIG_FILE": NO_CONFIG_FILE["TEMPORAL_CONFIG_FILE"],
    }
    assert page["secretsSet"] == {
        "MICROSOFT_APP_PASSWORD": True,
        "TEMPORAL_API_KEY": True,
        "TEMPORAL_TLS_CLIENT_KEY_DATA": False,
    }

    # External variables: read-only, as their libraries read them, masked, and never among the
    # values the page sends.
    network = p["sections"][3]
    assert [v["name"] for v in network["variables"] if v["external"]] == [
        "HTTPS_PROXY",
        "HTTP_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
    ]
    assert network["variables"][0]["aliases"] == ["https_proxy"]
    assert network["variables"][-1]["aliases"] == ["CURL_CA_BUNDLE"]
    assert "MSAL (requests)" in network["variables"][0]["external"]
    assert page["external"] == {
        "HTTPS_PROXY": {"set": True, "from": "HTTPS_PROXY", "value": "http://user:****@proxy.example:8080"},
        "HTTP_PROXY": {"set": True, "from": "http_proxy", "value": "plain:****@proxy2.example:3128"},
        "ALL_PROXY": {"set": False, "from": "", "value": ""},
        "NO_PROXY": {"set": False, "from": "", "value": ""},
        "SSL_CERT_FILE": {"set": False, "from": "", "value": ""},
        "SSL_CERT_DIR": {"set": False, "from": "", "value": ""},
        "REQUESTS_CA_BUNDLE": {"set": True, "from": "CURL_CA_BUNDLE", "value": "/etc/ca.pem"},
    }

    assert page["temporalProfile"] == {
        "file": NO_CONFIG_FILE["TEMPORAL_CONFIG_FILE"],
        "profile": "default",
        "variable": "TEMPORAL_CONFIG_FILE",
        "exists": False,
        "found": False,
        "error": "",
        "values": {},
        "secretsSet": {},
    }

    unset = json.loads((await get(new_server(), "/api/settings")).body)
    assert unset["values"] == {"TEMPORAL_CONFIG_FILE": NO_CONFIG_FILE["TEMPORAL_CONFIG_FILE"]}
    assert unset["secretsSet"] == {
        "MICROSOFT_APP_PASSWORD": False,
        "TEMPORAL_API_KEY": False,
        "TEMPORAL_TLS_CLIENT_KEY_DATA": False,
    }


async def test_settings_json_matches_the_go_pages_contract() -> None:
    """The same keys, in the same order, as the Go connectors' configui/main.go writes."""
    page = json.loads((await get(new_server({"HTTPS_PROXY": "http://p"}), "/api/settings")).body)
    assert list(page) == ["title", "programs", "values", "secretsSet", "external", "temporalProfile"]
    assert list(page["programs"][0]["sections"][0]) == ["title", "variables", "families"]
    assert list(page["external"]["HTTPS_PROXY"]) == ["set", "from", "value"]
    assert list(page["temporalProfile"]) == [
        "file",
        "profile",
        "variable",
        "exists",
        "found",
        "error",
        "values",
        "secretsSet",
    ]
    family = page["programs"][0]["sections"][2]["families"][0]
    assert list(family) == [
        "prefix",
        "help",
        "addButton",
        "addHelp",
        "example",
        "namePattern",
        "members",
        "instances",
    ]
    assert list(family["members"][0]) == ["suffix", "label", "help", "placeholder", "required", "secret"]


async def test_settings_temporal_profile(tmp_path: Path) -> None:
    """A value from the Temporal profile file is shown with the file and profile, a secret only as
    set; a gRPC header it sets is an instance; and the Test says which profile it read."""
    file = tmp_path / "temporal.toml"
    file.write_text(
        """
[profile.default]
address = "wrong:7233"

[profile.staging]
address = "staging.example:7233"
namespace = "from-file"
api_key = "file_key_never_sent"
grpc_meta = { x-tenant = "acme" }

[profile.staging.tls]
server_name = "staging.example"
server_ca_cert_path = "/etc/ca.pem"
"""
    )
    base = {"TEMPORAL_CONFIG_FILE": str(file), "TEMPORAL_PROFILE": "staging", "TEMPORAL_NAMESPACE": "from-env"}
    server = Server(base, programs(), PAGE_TITLE, temporal_timeout=1)
    resp = await get(server, "/api/settings")
    assert b"file_key_never_sent" not in resp.body
    assert b"acme" not in resp.body
    page = json.loads(resp.body)
    assert page["temporalProfile"] == {
        "file": str(file),
        "profile": "staging",
        "variable": "TEMPORAL_CONFIG_FILE",
        "exists": True,
        "found": True,
        "error": "",
        "values": {
            "TEMPORAL_ADDRESS": "staging.example:7233",
            "TEMPORAL_NAMESPACE": "from-file",
            "TEMPORAL_TLS": "true",
            "TEMPORAL_TLS_SERVER_CA_CERT_PATH": "/etc/ca.pem",
            "TEMPORAL_TLS_SERVER_NAME": "staging.example",
        },
        "secretsSet": {"TEMPORAL_API_KEY": True, "TEMPORAL_GRPC_META_X_TENANT": True},
    }
    assert page["values"]["TEMPORAL_NAMESPACE"] == "from-env", "the environment's value; the file's is a note"
    meta = page["programs"][0]["sections"][2]["families"][0]
    assert meta["instances"] == ["X_TENANT"], "a header the file sets is shown, so a value can override it"

    # The Test reads the profile the page's values choose, the file's values under the page's.
    raw, result = await post_test(
        server,
        {
            "program": "outbound",
            "values": {
                "TEMPORAL_CONFIG_FILE": str(file),
                "TEMPORAL_PROFILE": "staging",
                "TEMPORAL_ADDRESS": UNREACHABLE_TEMPORAL,
                "TEMPORAL_TLS": "false",
            },
        },
    )
    assert "file_key_never_sent" not in raw
    temporal = check_titled(result, "Temporal")
    assert temporal["passed"] == [
        f'Read profile "staging" from {file}; it sets TEMPORAL_ADDRESS, TEMPORAL_API_KEY, '
        "TEMPORAL_GRPC_META_X_TENANT, TEMPORAL_NAMESPACE, TEMPORAL_TLS, TEMPORAL_TLS_SERVER_CA_CERT_PATH, "
        "TEMPORAL_TLS_SERVER_NAME, each overridden by its variable if set."
    ]
    assert temporal["problems"][0].startswith(f"Failed to connect to Temporal at {UNREACHABLE_TEMPORAL}"), (
        "the page's address, not the file's"
    )

    _, result = await post_test(
        server,
        {"program": "outbound", "values": {"TEMPORAL_CONFIG_FILE": str(file), "TEMPORAL_PROFILE": "missing"}},
    )
    assert "Profile 'missing' not found" in check_titled(result, "Temporal")["problems"][0]

    file.write_text("[profile.staging\n")
    page = json.loads((await get(server, "/api/settings")).body)
    assert page["temporalProfile"]["error"].startswith("Configuration loading error: TOML parse error")
    assert page["temporalProfile"]["found"] is False


def test_temporal_section_lists_what_envconfig_reads() -> None:
    """Every variable temporalio's envconfig reads, as the Temporal SDK's core lists them, is in the
    Temporal section, and every setting a profile can have maps to one of them. Not
    TEMPORAL_CODEC_*, which the Python SDK drops, nor TEMPORAL_CLIENT_AUTHORITY, which it doesn't
    read."""
    every = {
        "TEMPORAL_ADDRESS": "a:1",
        "TEMPORAL_NAMESPACE": "n",
        "TEMPORAL_API_KEY": "k",
        "TEMPORAL_TLS": "true",
        "TEMPORAL_TLS_CLIENT_CERT_DATA": "c",
        "TEMPORAL_TLS_CLIENT_KEY_DATA": "k",
        "TEMPORAL_TLS_SERVER_CA_CERT_DATA": "ca",
        "TEMPORAL_TLS_SERVER_NAME": "s",
        "TEMPORAL_GRPC_META_X_TENANT": "t",
    }
    paths = {
        "TEMPORAL_TLS_CLIENT_CERT_PATH": "/c",
        "TEMPORAL_TLS_CLIENT_KEY_PATH": "/k",
        "TEMPORAL_TLS_SERVER_CA_CERT_PATH": "/ca",
    }
    for env in [every, {**every, **paths}]:
        if env is not every:
            for name in paths:
                del env[name.replace("_PATH", "_DATA")]
        prof = ClientConfigProfile.load(config_source=b"", override_env_vars=env)
        assert profile_variables(prof) == env, "envconfig read each, and profile_variables maps each back"
    for name in [*every, *paths, "TEMPORAL_PROFILE", "TEMPORAL_CONFIG_FILE", "TEMPORAL_TLS_DISABLE_HOST_VERIFICATION"]:
        assert PROGRAM.owns(name), name
    assert not PROGRAM.owns("TEMPORAL_CLIENT_AUTHORITY")
    for secret in ["TEMPORAL_API_KEY", "TEMPORAL_TLS_CLIENT_KEY_DATA", "TEMPORAL_GRPC_META_X_TENANT"]:
        assert PROGRAM.is_secret(secret), secret

    # TEMPORAL_TLS_DISABLE_HOST_VERIFICATION turns TLS on, as its help says, but the Python client
    # gets no setting for it.
    config = ClientConfigProfile.load(
        config_source=b"", override_env_vars={"TEMPORAL_TLS_DISABLE_HOST_VERIFICATION": "true"}
    ).to_client_connect_config()
    assert config == {"tls": TLSConfig()}


async def test_test_external_variables() -> None:
    """External variables come from where configui runs: the page can't send them, and a proxy's
    password never appears in the Test's output, though a library's error quotes the URL."""
    server = new_server()
    for name in ["HTTPS_PROXY", "https_proxy", "NO_PROXY", "SSL_CERT_FILE", "CURL_CA_BUNDLE"]:
        resp = await post(server, json.dumps({"program": "outbound", "values": {name: "http://x"}}))
        assert resp.status == 400, name
        assert f"{name} is read by " in resp.body.decode(), name
        assert "from the environment this page was started in" in resp.body.decode()

    checks = [
        Check(
            "Outbound Connector",
            problems=['ProxyError: invalid proxy address "http://u:pw%2Fsecret@proxy:bad"', "pw/secret alone"],
        )
    ]
    redact_all(checks, redactions(PROGRAM, {"https_proxy": "http://u:pw%2Fsecret@proxy:bad"}))
    assert checks[0].problems == ['ProxyError: invalid proxy address "http://u:****@proxy:bad"', "[REDACTED] alone"]


async def test_test_runs_with_the_processs_proxy_and_redacts_its_password(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Test runs with the external variables as configui was started with them; a library
    error quoting the proxy URL comes back masked."""
    server = new_server({"HTTPS_PROXY": "http://u:proxy_s3cret@proxy.example:8080"})

    def refuse(endpoint: str, http_client: Any, **kwargs: Any) -> dict[str, Any]:
        raise requests.exceptions.ProxyError("Unable to connect to proxy http://u:proxy_s3cret@proxy.example:8080")

    monkeypatch.setattr(msal.authority, "tenant_discovery", refuse)
    raw, result = await post_test(server, {"program": "outbound", "values": credentials()})
    assert "s3cret" not in raw
    assert check_titled(result, "Outbound Connector")["problems"] == [
        "Couldn't reach Microsoft Entra at https://login.microsoftonline.com: "
        "Unable to connect to proxy http://u:****@proxy.example:8080"
    ]


async def test_settings_json_for_a_family() -> None:
    """Families, which this connector doesn't have, take the Go page's shape too."""
    keys = Family(
        prefix="KEY_",
        members=[Member(label="Key", secret=True), Member(suffix="_HOSTS", label="Hosts", placeholder="h.example")],
        help="Keys.",
        add_button="Add key",
        add_help="Name it.",
        example="STRIPE",
    )
    p = Program("p", "P", "run p", [Section("Keys", families=[keys])])
    family_server = Server({"KEY_A": "s3cret", "KEY_A_HOSTS": "h", "KEY_B_HOSTS": "x"}, [ConfigProgram(p)], "T")
    page = json.loads((await get(family_server, "/api/settings")).body)
    [f] = page["programs"][0]["sections"][0]["families"]
    assert f == {
        "prefix": "KEY_",
        "help": "Keys.",
        "addButton": "Add key",
        "addHelp": "Name it.",
        "example": "STRIPE",
        "namePattern": INSTANCE_NAME_PATTERN,
        "members": [
            {"suffix": "", "label": "Key", "help": "", "placeholder": "", "required": "", "secret": True},
            {
                "suffix": "_HOSTS",
                "label": "Hosts",
                "help": "",
                "placeholder": "h.example",
                "required": "",
                "secret": False,
            },
        ],
        "instances": ["A", "B"],
    }
    assert page["values"] == {"KEY_A_HOSTS": "h", "KEY_B_HOSTS": "x"}
    assert page["secretsSet"] == {"KEY_A": True, "KEY_B": False}

    empty = json.loads((await get(Server({}, [ConfigProgram(p)], "T"), "/api/settings")).body)
    assert empty["programs"][0]["sections"][0]["families"][0]["instances"] == [], "an array, never null"


async def test_local_only() -> None:
    server = new_server()
    assert (await get(server, "/api/settings", host="evil.example:8090")).status == 403, "a Host other than localhost"
    assert (await get(server, "/", host="localhost.evil.example")).status == 403
    assert (await server.handle("GET", "/", None, None, b"")).status == 403, "no Host"
    for host in ["localhost", "localhost:8090", "127.0.0.1:8090", "[::1]:8090", "::1"]:
        assert (await get(server, "/api/settings", host=host)).status == 200, host

    resp = await post(server, "{}", content_type="text/plain")
    assert (resp.status, resp.body) == (415, b"send JSON\n"), "a POST that isn't JSON"

    page = await get(server, "/")
    assert (page.status, page.content_type) == (200, "text/html; charset=utf-8")
    assert page.body == INDEX_HTML.read_bytes()
    assert (await get(server, "/?x=1")).status == 200
    assert (await get(server, "/nothing")).status == 404
    not_allowed = await server.handle("GET", "/api/test", "localhost", None, b"")
    assert (not_allowed.status, not_allowed.headers) == (405, {"Allow": "POST"})


async def test_test_refuses_a_bad_request() -> None:
    server = new_server()
    for body, want in {
        '{"program":': "bad request",
        "[]": "bad request",
        '{"program":"outbound","values":{"A":1}}': "bad request",
        '{"program":"relay"}': 'unknown program "relay"',
        "{}": 'unknown program ""',
        '{"program":"outbound","values":{"A=B":"x"}}': '"A=B" isn\'t a variable name',
        '{"program":"outbound","values":{"1ABC":"x"}}': '"1ABC" isn\'t a variable name',
        '{"program":"outbound","values":{"":"x"}}': '"" isn\'t a variable name',
        '{"program":"outbound","values":{"A B":"x"}}': '"A B" isn\'t a variable name',
        '{"program":"outbound","values":{"A\\u0000":"x"}}': "isn't a variable name",
        '{"program":"outbound","values":{"\\u00c4":"x"}}': "isn't a variable name",
    }.items():
        resp = await post(server, body)
        assert resp.status == 400, body
        assert want in resp.body.decode(), (body, resp.body)


async def test_settings_check_reports_every_problem_as_startup_does() -> None:
    values = {
        "MICROSOFT_TENANT_ID": " ",
        "MICROSOFT_APP_PASSWORD": "typed_s3cret",
        "TEMPORAL_ADDRESS": UNREACHABLE_TEMPORAL,
    }
    raw, result = await post_test(new_server(), {"program": "outbound", "values": values})
    assert result["ok"] is False
    assert "s3cret" not in raw

    with pytest.raises(ValueError) as startup:
        Settings.from_env(values)
    settings = check_titled(result, "Settings")
    assert settings["problems"] == str(startup.value).split("\n")
    assert settings["problems"] == ["MICROSOFT_TENANT_ID is required", "MICROSOFT_APP_ID is required"]
    assert check_titled(result, "Temporal")["problems"][0].startswith(
        f"Failed to connect to Temporal at {UNREACHABLE_TEMPORAL}"
    )
    assert check_titled(result, "Outbound Connector") == {
        "title": "Outbound Connector",
        "skipped": "Fix the settings first.",
    }


def test_page_env() -> None:
    """The page's values replace every variable the program owns but the external ones; others pass
    through."""
    base = {
        "HOME": "/home/x",
        "TEMPORAL_TLS_CLIENT_CERT_PATH": "/cert",
        "MICROSOFT_TENANT_ID": "old-tenant",
        "MICROSOFT_APP_ID": "old-app",
        "NEXUS_TASK_QUEUE": "old-queue",
        "MICROSOFT_APP_PASSWORD": "kept",
        "TEMPORAL_API_KEY": "removed",
        "HTTPS_PROXY": "http://proxy.example:8080",  # external: the page can't change it
        "no_proxy": "internal.example",  # an external variable's alias
    }
    env = page_env(
        base,
        PROGRAM,
        TestRequest(
            values={
                "MICROSOFT_TENANT_ID": "new-tenant",
                "NEXUS_TASK_QUEUE": "  ",
                "MICROSOFT_APP_PASSWORD": "ignored: kept",
                "EXTRA": "added",
            },
            keep_secrets={"MICROSOFT_APP_PASSWORD": True, "HOME": True},
        ),
    )
    assert env == {
        "HOME": "/home/x",
        "MICROSOFT_TENANT_ID": "new-tenant",
        "MICROSOFT_APP_PASSWORD": "kept",
        "EXTRA": "added",
        "HTTPS_PROXY": "http://proxy.example:8080",
        "no_proxy": "internal.example",
    }


def _b64(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


TOKEN = ".".join(
    [
        _b64({"alg": "none"}),
        _b64({"aud": "https://api.botframework.com", "exp": 4102444800}),
        base64.urlsafe_b64encode(b"never_shown").decode().rstrip("="),
    ]
)
"""A JWT, which the Teams SDK parses."""


class FakeEntra:
    """Fakes Microsoft Entra at MSAL's two network steps, so the Teams SDK's App, TokenManager and
    MSAL run for real without a network: the authority's OIDC discovery (msal.authority's
    tenant_discovery, raising as it does for Entra's 400) and the client-credentials request
    (ConfidentialClientApplication.acquire_token_for_client, returning MSAL's result dicts). Tenant
    "good" has app "app" with password "right_s3cret", and "expired_s3cret" has expired; tenant
    "echo" refuses with a description that quotes the password, which the page must redact;
    tenant "offline" can't be reached."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.requests: list[tuple[str, str, list[str]]] = []
        """(token endpoint, client ID, scopes) of each token request."""
        monkeypatch.setattr(msal.authority, "tenant_discovery", self.tenant_discovery)
        fake = self

        def acquire_token_for_client(
            app: msal.ConfidentialClientApplication, scopes: list[str], **kwargs: Any
        ) -> dict[str, Any]:
            assert app.authority.token_endpoint is not None
            fake.requests.append((app.authority.token_endpoint, app.client_id, scopes))
            return fake.answer(app.authority.tenant, app.client_id, str(app.client_credential))

        monkeypatch.setattr(msal.ConfidentialClientApplication, "acquire_token_for_client", acquire_token_for_client)

    @staticmethod
    def tenant_discovery(endpoint: str, http_client: Any, **kwargs: Any) -> dict[str, Any]:
        base, tenant = endpoint.split("/")[2], endpoint.split("/")[3]
        if tenant == "offline":
            raise requests.exceptions.ConnectionError(f"HTTPSConnectionPool(host='{base}', port=443): refused")
        if tenant in ("good", "echo"):
            url = f"https://{base}/{tenant}"
            return {
                "issuer": f"{url}/v2.0",
                "authorization_endpoint": f"{url}/oauth2/v2.0/authorize",
                "token_endpoint": f"{url}/oauth2/v2.0/token",
            }
        code, description = (
            (
                900023,
                f"Specified tenant identifier '{tenant}' is neither a valid DNS name, nor a valid external domain.",
            )
            if " " in tenant
            else (90002, f"Tenant '{tenant}' not found.")
        )
        body = {
            "error": "invalid_tenant",
            "error_description": f"AADSTS{code}: {description} Trace ID: 1 Correlation ID: 2",
            "error_codes": [code],
        }
        # As msal.authority.tenant_discovery reports Entra's 400.
        raise ValueError(f"OIDC Discovery failed on {endpoint}. HTTP status: 400, Error: {json.dumps(body)}")

    @staticmethod
    def answer(tenant: str, client_id: str, secret: str) -> dict[str, Any]:
        def error(error: str, code: int, description: str) -> dict[str, Any]:
            return {
                "error": error,
                "error_description": f"AADSTS{code}: {description} Trace ID: 1 Correlation ID: 2",
                "error_codes": [code],
            }

        if tenant == "echo":
            return error("invalid_request", 9999999, f"Something about {secret}.")
        if client_id != "app":
            return error("unauthorized_client", 700016, f"Application with identifier '{client_id}' was not found.")
        if secret == "expired_s3cret":
            return error("invalid_client", 7000222, "The provided client secret keys for app 'app' are expired.")
        if secret != "right_s3cret":
            return error("invalid_client", 7000215, "Invalid client secret provided.")
        return {"token_type": "Bearer", "expires_in": 3599, "access_token": TOKEN}


@pytest.fixture
def entra(monkeypatch: pytest.MonkeyPatch) -> FakeEntra:
    return FakeEntra(monkeypatch)


def credentials(tenant: str = "good", app: str = "app", password: str = "right_s3cret") -> dict[str, str]:
    return {
        "MICROSOFT_TENANT_ID": tenant,
        "MICROSOFT_APP_ID": app,
        "MICROSOFT_APP_PASSWORD": password,
        "TEMPORAL_ADDRESS": UNREACHABLE_TEMPORAL,
        # The page sends every variable it shows; unsent, the Test would read the developer's profile file.
        **NO_CONFIG_FILE,
    }


async def test_connector_check_gets_a_bot_framework_token_through_the_teams_sdk(entra: FakeEntra) -> None:
    raw, result = await post_test(new_server(), {"program": "outbound", "values": credentials()})
    connector = check_titled(result, "Outbound Connector")
    assert connector == {
        "title": "Outbound Connector",
        "passed": [
            "Microsoft Entra gave app app in tenant good a Bot Framework token through the Teams SDK, as the "
            "Outbound Connector gets one, so the tenant ID, app ID and password are right."
        ],
    }
    assert "s3cret" not in raw
    assert TOKEN.split(".")[2] not in raw
    assert entra.requests == [
        ("https://login.microsoftonline.com/good/oauth2/v2.0/token", "app", ["https://api.botframework.com/.default"])
    ]


async def test_connector_check_uses_the_pages_cloud_not_the_processs(
    entra: FakeEntra, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Teams SDK reads CLOUD from the process's environment unless it is handed one; the shared
    builder hands it the page's."""
    monkeypatch.setenv("CLOUD", "China")
    _, result = await post_test(new_server(), {"program": "outbound", "values": {**credentials(), "CLOUD": "usgov"}})
    assert "passed" in check_titled(result, "Outbound Connector")
    assert entra.requests == [
        ("https://login.microsoftonline.us/good/oauth2/v2.0/token", "app", ["https://api.botframework.us/.default"])
    ]

    entra.requests.clear()
    _, result = await post_test(new_server(), {"program": "outbound", "values": credentials()})
    assert entra.requests[0][0].startswith("https://login.microsoftonline.com/"), "CLOUD unset on the page: Public"


async def test_connector_check_uses_a_kept_password_and_never_returns_it(entra: FakeEntra) -> None:
    server = new_server({"MICROSOFT_APP_PASSWORD": "right_s3cret"})
    values = credentials(password="")
    del values["MICROSOFT_APP_PASSWORD"]
    raw, result = await post_test(
        server, {"program": "outbound", "values": values, "keepSecrets": {"MICROSOFT_APP_PASSWORD": True}}
    )
    assert "passed" in check_titled(result, "Outbound Connector")
    assert len(entra.requests) == 1
    assert "s3cret" not in raw

    # Not kept and not typed: unset, though it is set where configui runs.
    _, result = await post_test(server, {"program": "outbound", "values": {**values, "MICROSOFT_APP_PASSWORD": ""}})
    assert check_titled(result, "Settings")["problems"] == ["MICROSOFT_APP_PASSWORD is required"]


async def test_connector_check_names_the_wrong_variable(entra: FakeEntra) -> None:
    server = new_server()
    for values, want in [
        (credentials(tenant="wrong"), 'MICROSOFT_TENANT_ID: Microsoft Entra has no tenant "wrong" (AADSTS90002).'),
        (
            credentials(tenant="not a tenant"),
            'MICROSOFT_TENANT_ID: "not a tenant" isn\'t a tenant ID or domain (AADSTS900023).',
        ),
        (credentials(app="wrong-app"), 'MICROSOFT_APP_ID: tenant "good" has no app "wrong-app" (AADSTS700016).'),
        (
            credentials(password="wrong_s3cret"),
            "MICROSOFT_APP_PASSWORD: Microsoft Entra refused it as the app's client secret (AADSTS7000215).",
        ),
        (
            credentials(password="expired_s3cret"),
            "MICROSOFT_APP_PASSWORD: the client secret has expired (AADSTS7000222).",
        ),
    ]:
        raw, result = await post_test(server, {"program": "outbound", "values": values})
        assert result["ok"] is False
        [problem] = check_titled(result, "Outbound Connector")["problems"]
        assert problem.startswith(want), problem
        assert "s3cret" not in raw


async def test_connector_check_redacts_the_password_from_an_unknown_error(entra: FakeEntra) -> None:
    raw, result = await post_test(new_server(), {"program": "outbound", "values": credentials(tenant="echo")})
    assert "s3cret" not in raw
    assert check_titled(result, "Outbound Connector")["problems"] == [
        "Microsoft Entra refused the token request for app app in tenant echo: "
        "AADSTS9999999: Something about [REDACTED]."
    ]


async def test_connector_check_reports_an_unreachable_entra(entra: FakeEntra) -> None:
    _, result = await post_test(new_server(), {"program": "outbound", "values": credentials(tenant="offline")})
    [problem] = check_titled(result, "Outbound Connector")["problems"]
    assert problem.startswith("Couldn't reach Microsoft Entra at https://login.microsoftonline.com: "), problem


def test_the_outbound_connector_never_imports_configui() -> None:
    code = (
        "import sys, nexus_connector_teams.worker\n"
        "print([m for m in sys.modules if m.startswith('nexus_connector_teams.configui')])"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


@pytest.mark.e2e
async def test_temporal_check_against_a_dev_server() -> None:
    """The namespace exists, and the Test reports a missing endpoint with the command to create it,
    then finds the endpoint once it exists."""
    env = await WorkflowEnvironment.start_local(
        namespace="connectors", dev_server_existing_path=shutil.which("temporal")
    )
    try:
        address = env.client.service_client.config.target_host
        task_queue = f"nexus-connector-teams-{uuid.uuid4()}"
        server = Server(NO_CONFIG_FILE, programs(), PAGE_TITLE, temporal_timeout=10)
        request = {
            "program": "outbound",
            "values": {**credentials(), "TEMPORAL_ADDRESS": address, "NEXUS_TASK_QUEUE": task_queue},
        }
        _, result = await post_test(server, request)
        temporal = check_titled(result, "Temporal")
        assert temporal["passed"] == [
            f"No Temporal profile file at {NO_CONFIG_FILE['TEMPORAL_CONFIG_FILE']}: "
            "only the TEMPORAL_* variables apply.",
            f"Connected to Temporal at {address}.",
            'Namespace "connectors" exists.',
        ]
        [problem] = temporal["problems"]
        assert f'No Nexus endpoint targets namespace "connectors" and task queue "{task_queue}"' in problem
        assert (
            "temporal operator nexus endpoint create --name teams-endpoint --target-namespace connectors "
            f"--target-task-queue {task_queue} --description-file ./endpoint-description.md"
        ) in problem

        await env.create_nexus_endpoint(f"teams-endpoint-{uuid.uuid4().hex[:8]}", task_queue)
        _, result = await post_test(server, request)
        temporal = check_titled(result, "Temporal")
        assert "problems" not in temporal
        assert temporal["passed"][-1].endswith(f'targets namespace "connectors" and task queue "{task_queue}".')

        request["values"]["TEMPORAL_NAMESPACE"] = "missing"
        _, result = await post_test(server, request)
        assert check_titled(result, "Temporal")["problems"][0].startswith('Namespace "missing" doesn\'t exist.')
    finally:
        await env.shutdown()


# --- split_addr and main() tests ---

from nexus_connector_teams.configui.__main__ import main as configui_main  # noqa: E402
from nexus_connector_teams.configui.__main__ import split_addr  # noqa: E402


def test_split_addr_simple() -> None:
    assert split_addr("localhost:8090") == ("localhost", 8090)


def test_split_addr_ipv6() -> None:
    assert split_addr("[::1]:9090") == ("::1", 9090)


def test_split_addr_no_port_raises() -> None:
    with pytest.raises(ValueError, match="isn't host:port"):
        split_addr("localhost")


def test_split_addr_non_digit_port_raises() -> None:
    with pytest.raises(ValueError, match="isn't host:port"):
        split_addr("localhost:abc")


def test_configui_main_bad_addr_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(SystemExit) as exc:
        configui_main(["--addr", "no-port"])
    assert "--addr" in str(exc.value)


def test_configui_main_non_loopback_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(SystemExit) as exc:
        configui_main(["--addr", "192.168.1.1:8090"])
    assert "localhost" in str(exc.value)


def test_configui_main_calls_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    import nexus_connector_teams.configui.__main__ as configui_main_module

    served: list[tuple[Server, str, int]] = []

    def fake_serve(server: Server, host: str, port: int) -> None:
        served.append((server, host, port))

    monkeypatch.setattr(configui_main_module, "serve", fake_serve)
    configui_main(["--addr", "localhost:8091"])
    assert len(served) == 1
    assert served[0][1] == "localhost"
    assert served[0][2] == 8091
