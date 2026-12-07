"""The setup page's server: index.html, GET /api/settings and POST /api/test.

A port of the Go connectors' configui/main.go, with the same JSON contract, so index.html is the
same file in every connector repo. This module and temporal.py are generic; connector.py says what
is particular to this repo.

It never changes its own environment: a Test runs against a dict built from the environment it
was started in, with the page's values in place of every variable the program owns but the
external ones, which their libraries read from the process's environment. It never sends a
secret's value to the page, shows an external variable's secret parts masked, and redacts both
from the Test's messages.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
from collections.abc import Awaitable, Mapping, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any

from ..settings import INSTANCE_NAME_PATTERN, Env, Family, Program, SettingsError, Variable, external_value, get
from .program import Check, ConfigProgram
from .temporal import TEMPORAL_TIMEOUT_SECONDS, check_temporal, describe_profile

logger = logging.getLogger(__name__)

PAGE = resources.files("nexus_connector_teams.configui").joinpath("index.html").read_bytes()


@dataclass
class Response:
    status: int
    content_type: str
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)


def _text(status: int, message: str, **headers: str) -> Response:
    return Response(status, "text/plain; charset=utf-8", (message + "\n").encode(), headers)


def _json(value: Any) -> Response:
    return Response(200, "application/json", (json.dumps(value, ensure_ascii=False) + "\n").encode())


def q(s: str) -> str:
    """s in double quotes, as Go's %q writes it."""
    return json.dumps(s, ensure_ascii=False)


def loopback(host: str) -> bool:
    host = host.strip("[]")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _host_without_port(host: str) -> str:
    """Host with its port removed, as Go's net.SplitHostPort, or as is if it has none."""
    if host.startswith("["):
        end = host.find("]")
        if end != -1 and host[end + 1 :].startswith(":"):
            return host[1:end]
        return host
    if host.count(":") == 1:
        return host.split(":", 1)[0]
    return host


_VALID_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def valid_name(name: str) -> bool:
    """Whether name can be an environment variable's name in a shell."""
    return _VALID_NAME.fullmatch(name) is not None


class BadRequest(ValueError):
    pass


@dataclass
class TestRequest:
    """The page's values for one program. values holds every variable the page shows or added, a
    blank value meaning unset, and a secret only if one was typed. keep_secrets names the secrets
    to use as they are set where configui runs, which the page doesn't know. fields are the
    program's test fields."""

    __test__ = False  # not a pytest test class

    program: str = ""
    values: dict[str, str] = field(default_factory=dict)
    keep_secrets: dict[str, bool] = field(default_factory=dict)
    fields: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_json(cls, body: bytes) -> TestRequest:
        try:
            raw = json.loads(body)
        except (ValueError, UnicodeDecodeError) as e:
            raise BadRequest(str(e)) from None
        if not isinstance(raw, dict):
            raise BadRequest("the request must be a JSON object")
        program = raw.get("program")
        if program is not None and not isinstance(program, str):
            raise BadRequest('"program" must be a string')
        return cls(
            program=program or "",
            values=_object_of(raw, "values", str),
            keep_secrets=_object_of(raw, "keepSecrets", bool),
            fields=_object_of(raw, "fields", str),
        )


def _object_of(raw: dict[str, Any], key: str, kind: type) -> dict[str, Any]:
    value = raw.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(isinstance(v, kind) for v in value.values()):
        raise BadRequest(f"{q(key)} must be an object of {kind.__name__} values")
    return value


def page_env(base: Env, p: Program, req: TestRequest) -> dict[str, str]:
    """The environment a test runs with: base, with the page's values in place of every variable
    the program owns. An owned variable the page doesn't send is unset, unless it is a secret the
    page keeps. Variables the program doesn't own, such as HOME, stay as they are unless the page
    sends them. External variables stay as they are: their library reads them from the process's
    environment, which is base, whatever the test's env says."""
    env = {
        name: v
        for name, v in base.items()
        if not p.owns(name)
        or p.external(name) is not None
        or (req.keep_secrets.get(name) is True and p.is_secret(name))
    }
    for name, v in req.values.items():
        if req.keep_secrets.get(name) is True and p.is_secret(name):
            continue
        if v.strip() == "":
            env.pop(name, None)
        else:
            env[name] = v
    return env


def redactions(p: Program, env: Env) -> list[tuple[str, str]]:
    """What redact_all replaces, as pairs of old and new: the value of every external variable
    with a mask, and its aliases', by its masked value; then its secret parts, and the value of
    every secret of p, set in env, by [REDACTED]."""
    masked: list[tuple[str, str]] = []
    secrets: list[str] = []
    for v in p.variables():
        if v.mask is None:
            continue
        for name in [v.name, *v.aliases]:
            if value := get(env, name):
                m, parts = v.mask(value)
                masked.append((value, m))
                secrets += parts
    for name, value in env.items():
        external = p.external(name)
        if p.is_secret(name) or (external is not None and external.secret):
            secrets.append(value)
    return masked + [(s, "[REDACTED]") for s in secrets if s]


def redact_all(checks: list[Check], replacements: Sequence[tuple[str, str]]) -> None:
    """Makes the replacements in the checks' messages, as Go's strings.Replacer does: at each
    position, the first pair whose old string matches, without overlaps. So every secret becomes
    [REDACTED], a proxy URL its masked form. The checks already name variables, never values; this
    makes sure no message an outside library wrote shows one."""
    olds = [old for old, _ in replacements if old]
    if not olds:
        return
    new = {}
    for old, n in replacements:
        new.setdefault(old, n)
    pattern = re.compile("|".join(re.escape(old) for old in olds))

    def redact(line: str) -> str:
        return pattern.sub(lambda m: new[m.group(0)], line)

    for c in checks:
        c.problems = [redact(line) for line in c.problems]
        c.warnings = [redact(line) for line in c.warnings]
        c.passed = [redact(line) for line in c.passed]
        c.skipped = redact(c.skipped)


class Server:
    """The page and its API. env is the environment it shows and tests against, with the page's
    values in place of the program's: the process's, except in tests."""

    def __init__(
        self,
        env: Env,
        programs: list[ConfigProgram],
        title: str,
        temporal_timeout: float = TEMPORAL_TIMEOUT_SECONDS,
    ) -> None:
        self.env = env
        self.programs = programs
        self.title = title
        self.temporal_timeout = temporal_timeout

    async def handle(
        self, method: str, target: str, host: str | None, content_type: str | None, body: bytes
    ) -> Response:
        """Answers one request, as Go's ServeMux behind localOnly would."""
        # localOnly: refuse a Host that isn't localhost, so a page on another site can't reach the
        # API through a DNS name that resolves to this machine, and POSTs that aren't JSON, which a
        # page on another site can't send here without the browser asking first.
        if not loopback(_host_without_port(host or "")):
            return _text(403, "this page only answers on localhost")
        if method == "POST" and content_type != "application/json":
            return _text(415, "send JSON")

        path = target.split("?", 1)[0]
        routes = {"/": "GET", "/api/settings": "GET", "/api/test": "POST"}
        if path not in routes:
            return _text(404, "404 page not found")
        allowed = routes[path]
        if method != allowed and not (method == "HEAD" and allowed == "GET"):
            return _text(405, "Method Not Allowed", Allow="GET, HEAD" if allowed == "GET" else allowed)
        if path == "/":
            return Response(200, "text/html; charset=utf-8", PAGE)
        if path == "/api/settings":
            return _json(self.describe())
        return await self.test(body)

    def describe(self) -> dict[str, Any]:
        """The page's JSON for self.env: the programs, their sections, variables, families and test
        fields, and the values set now. A secret's value is never sent, only whether it is set."""
        values: dict[str, str] = {}
        secrets_set: dict[str, bool] = {}
        external: dict[str, dict[str, Any]] = {}
        profile = describe_profile(self.env, self.programs)

        def show(name: str, secret: bool) -> None:
            v = get(self.env, name)
            if secret:
                secrets_set[name] = v != ""
            elif v != "":
                values[name] = v
            # A non-secret that isn't set: the page shows its default.

        programs: list[dict[str, Any]] = []
        for p in self.programs:
            sections: list[dict[str, Any]] = []
            for sec in p.settings.sections:
                variables: list[dict[str, Any]] = []
                for v in sec.variables:
                    variables.append(
                        {
                            "name": v.name,
                            "help": v.help,
                            "default": v.default,
                            "required": v.required,
                            "secret": v.secret,
                            "external": v.external,
                            "aliases": list(v.aliases),
                        }
                    )
                    if v.external:
                        external[v.name] = describe_external(self.env, v)
                    else:
                        show(v.name, v.secret)
                families: list[dict[str, Any]] = []
                for f in sec.families:
                    instances = family_instances(f, self.env, profile)
                    members: list[dict[str, Any]] = []
                    for m in f.members:
                        members.append(
                            {
                                "suffix": m.suffix,
                                "label": m.label,
                                "help": m.help,
                                "placeholder": m.placeholder,
                                "required": m.required,
                                "secret": m.secret,
                            }
                        )
                        for inst in instances:
                            show(f.name(inst, m), m.secret)
                    families.append(
                        {
                            "prefix": f.prefix,
                            "help": f.help,
                            "addButton": f.add_button,
                            "addHelp": f.add_help,
                            "example": f.example,
                            "namePattern": INSTANCE_NAME_PATTERN,
                            "members": members,
                            "instances": instances,
                        }
                    )
                sections.append({"title": sec.title, "variables": variables, "families": families})
            programs.append(
                {
                    "id": p.settings.id,
                    "name": p.settings.name,
                    "command": p.settings.command,
                    "sections": sections,
                    "testFields": [t.to_json() for t in p.test_fields],
                }
            )
        return {
            "title": self.title,
            "programs": programs,
            "values": values,
            "secretsSet": secrets_set,
            "external": external,
            "temporalProfile": profile,
        }

    async def test(self, body: bytes) -> Response:
        try:
            req = TestRequest.from_json(body)
        except BadRequest as e:
            return _text(400, f"bad request: {e}")
        p = next((p for p in self.programs if p.settings.id == req.program), None)
        if p is None:
            return _text(400, f"unknown program {q(req.program)}")
        for name in req.values:
            if not valid_name(name):
                return _text(
                    400,
                    f"{q(name)} isn't a variable name: use letters, digits and underscores, not starting with a digit",
                )
            if (v := p.settings.external(name)) is not None:
                return _text(
                    400,
                    f"{name} is read by {v.external} from the environment this page was started in, so the page "
                    "can't change it: set it in your shell or service definition and start the page again",
                )
        env = page_env(self.env, p.settings, req)
        checks = await self.run(p, env, req.fields)
        redact_all(checks, redactions(p.settings, env))
        return _json({"ok": not any(c.problems for c in checks), "checks": [c.to_json() for c in checks]})

    async def run(self, p: ConfigProgram, env: Env, fields: Mapping[str, str]) -> list[Check]:
        """Tests env for p: the settings, exactly as the program checks them at startup, then
        Temporal, then the program's own check."""
        settings_check = Check("Settings")
        try:
            p.settings.load(env)
        except SettingsError as e:
            settings_check.problems = str(e).split("\n")
        else:
            settings_check.passed = [f"Every variable is valid, as {p.settings.command} checks them at startup."]
        checks = [settings_check]
        if p.client_config is not None:
            checks.append(await _guarded("Temporal", check_temporal(p, env, self.temporal_timeout)))
        if p.check is not None:
            checks.append(await _guarded(p.settings.name, p.check(env, fields)))
        return checks


def describe_external(env: Env, v: Variable[Any]) -> dict[str, Any]:
    """v as its library reads it from env, masked: the page's JSON "external" entry, as the Go
    page's: whether it is set, the name it was read under ("" if unset), and what may be shown of
    its value ("" for a secret or one that isn't set)."""
    value, read_as = external_value(env, v)
    shown = ""
    if not v.secret and read_as:
        shown = v.mask(value)[0] if v.mask is not None else value
    return {"set": read_as != "", "from": read_as, "value": shown}


def family_instances(f: Family[Any], env: Env, profile: Mapping[str, Any] | None) -> list[str]:
    """f's instances set in env, and those the Temporal profile sets, sorted."""
    instances = set(f.instances(env))
    if profile is not None:
        for name in [*profile["values"], *profile["secretsSet"]]:
            if (split := f.split(name)) is not None:
                instances.add(split[0])
    return sorted(instances)


async def _guarded(title: str, check: Awaitable[Check]) -> Check:
    """check's result, or a problem saying it failed unexpectedly. The message is redacted with the
    others."""
    try:
        return await check
    except Exception as e:
        return Check(title, problems=[f"The check failed unexpectedly: {type(e).__name__}: {e}"])


def serve(server: Server, host: str, port: int) -> None:
    """Serves server on host:port until interrupted. Each request runs in its own thread with its
    own event loop."""

    class Handler(BaseHTTPRequestHandler):
        def _answer(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length > 0 else b""
            resp = asyncio.run(
                server.handle(method, self.path, self.headers.get("Host"), self.headers.get("Content-Type"), body)
            )
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.content_type)
            self.send_header("Content-Length", str(len(resp.body)))
            for name, value in resp.headers.items():
                self.send_header(name, value)
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(resp.body)

        def do_GET(self) -> None:
            self._answer("GET")

        def do_HEAD(self) -> None:
            self._answer("HEAD")

        def do_POST(self) -> None:
            self._answer("POST")

        def do_PUT(self) -> None:
            self._answer("PUT")

        def do_DELETE(self) -> None:
            self._answer("DELETE")

        def log_message(self, format: str, *args: Any) -> None:
            # Request lines only; bodies, which can hold typed secrets, are never logged.
            logger.info("%s %s", self.address_string(), format % args)

    httpd = ThreadingHTTPServer((host, port), Handler)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
