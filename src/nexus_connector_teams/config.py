"""Every environment variable the Outbound Connector reads, in the order the setup page (configui) and
docs/setup.md show them.

The Outbound Connector loads its configuration through PROGRAM (`Settings.from_env`), the setup page shows
it, and `make docs` generates docs/setup.md's table from it. Add a new variable here only, with
its help text and parse function, then run `make docs`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from microsoft_teams.api.auth.cloud_environment import PUBLIC, CloudEnvironment
from microsoft_teams.api.auth.cloud_environment import from_name as cloud_from_name
from temporalio.envconfig import ClientConfig, ClientConnectConfig

from .logs import FORMATS, LEVELS
from .settings import Env, Program, Section, Temporal, Variable, mask_url_password

DEFAULT_SERVICE_URL = "https://smba.trafficmanager.net/teams/"
DEFAULT_TASK_QUEUE = "nexus-connector-teams"
DEFAULT_NAMESPACE = "connectors"
DEFAULT_TEMPORAL_ADDRESS = "localhost:7233"


def _required(name: str):
    def parse(value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError(f"{name} is required")
        return value

    return parse


def _optional(default: str):
    def parse(value: str) -> str:
        return value.strip() or default

    return parse


TENANT_ID = Variable(
    name="MICROSOFT_TENANT_ID",
    required="yes",
    help="The Entra tenant (directory) ID: the app registration's Directory (tenant) ID.",
    parse=_required("MICROSOFT_TENANT_ID"),
)
APP_ID = Variable(
    name="MICROSOFT_APP_ID",
    required="yes",
    help="The Entra app's application (client) ID, also the bot's ID.",
    parse=_required("MICROSOFT_APP_ID"),
)
APP_PASSWORD = Variable(
    name="MICROSOFT_APP_PASSWORD",
    required="yes",
    secret=True,
    help="A client secret of the Entra app (its value, not its secret ID), from Certificates & secrets. "
    "Never logged. Keep it out of your shell history: "
    "`read -rs MICROSOFT_APP_PASSWORD && export MICROSOFT_APP_PASSWORD`.",
    parse=_required("MICROSOFT_APP_PASSWORD"),
)
CLOUD_NAMES = ["Public", "USGov", "USGovDoD", "China"]
"""The names the Teams SDK's `cloud_environment.from_name` accepts, in any case."""


def _cloud(value: str) -> CloudEnvironment:
    value = value.strip()
    if not value:
        return PUBLIC
    try:
        return cloud_from_name(value)
    except ValueError:
        raise ValueError(f"CLOUD must be one of {', '.join(CLOUD_NAMES)}; got {value!r}") from None


def _oauth_url(value: str) -> str:
    value = value.strip().rstrip("/")
    if not value:
        return ""
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(
            f"OAUTH_URL must be an http or https URL, such as https://europe.token.botframework.com; got {value!r}"
        )
    return value


CLOUD = Variable(
    name="CLOUD",
    default="Public",
    help=f"The Microsoft cloud the bot is in: `{'`, `'.join(CLOUD_NAMES)}`, in any case (`USGov` is GCC High). It "
    "sets the Microsoft Entra login endpoint, the Bot Framework token scope and the default `OAUTH_URL`. The "
    "Outbound Connector hands it to the Teams SDK, which would otherwise read `CLOUD` from the environment itself, "
    "so the setup page's Test uses the page's value. `TEAMS_SERVICE_URL`'s default is the public cloud's.",
    parse=_cloud,
)
SERVICE_URL = Variable(
    name="TEAMS_SERVICE_URL",
    default=DEFAULT_SERVICE_URL,
    help="The Bot Framework service URL, for a call that has no `serviceUrl`.",
    parse=_optional(DEFAULT_SERVICE_URL),
)
OAUTH_URL = Variable(
    name="OAUTH_URL",
    default="the cloud's Bot Framework token service",
    help="The Bot Framework token service for user sign-in (OAuth), such as `https://europe.token.botframework.com` "
    "for a regional bot. The Teams SDK uses it only for user-token and sign-in calls, which the Outbound "
    "Connector doesn't make. The Outbound Connector hands it to the Teams SDK, which would otherwise read "
    "`OAUTH_URL` from the environment itself.",
    parse=_oauth_url,
)
TASK_QUEUE = Variable(
    name="NEXUS_TASK_QUEUE",
    default=DEFAULT_TASK_QUEUE,
    help="The shared task queue the Nexus endpoint targets. Two copies serving different bots in one namespace "
    "need different task queues. Each process also polls its own private stream queue, `<queue>-stream-<hex>`.",
    parse=_optional(DEFAULT_TASK_QUEUE),
)


def _log_level(value: str) -> int:
    value = value.strip() or "info"
    if value not in LEVELS:
        raise ValueError(f"LOG_LEVEL must be {', '.join(LEVELS)}; got {value!r}")
    return LEVELS[value]


def _log_format(value: str) -> str:
    value = value.strip() or "text"
    if value not in FORMATS:
        raise ValueError(f"LOG_FORMAT must be {', '.join(FORMATS)}; got {value!r}")
    return value


LOG_LEVEL = Variable(
    name="LOG_LEVEL",
    default="info",
    help="The least severe log lines written: `debug`, `info`, `warn` or `error`. At `info`, one line per "
    "operation with its outcome.",
    parse=_log_level,
)
LOG_FORMAT = Variable(
    name="LOG_FORMAT",
    default="text",
    help="`text` (`key=value` pairs) or `json` (one object per line), to stderr.",
    parse=_log_format,
)

_HTTP_LIBRARIES = "the Teams SDK (httpx2) and MSAL (requests)"
_PROXY_READ = (
    "Both read it through Python's `urllib.request.getproxies`, which reads the lower-case name first: when that is "
    "set, even empty, the upper-case one is ignored. With no proxy variable set, on macOS and Windows they use the "
    "system's proxy settings. The connection to Temporal never uses a proxy."
)

NETWORK_VARIABLES: list[Variable[str]] = [
    Variable(
        name="HTTPS_PROXY",
        default="none",
        external=_HTTP_LIBRARIES,
        aliases=["https_proxy"],
        aliases_first=True,
        mask=mask_url_password,
        help="The proxy for requests to `https` URLs: the Teams SDK's Bot Framework calls and MSAL's Microsoft Entra "
        "token requests. Such as `http://proxy.example:8080`, or `http://user:password@proxy.example:8080` for a "
        "proxy that asks for a password. " + _PROXY_READ,
    ),
    Variable(
        name="HTTP_PROXY",
        default="none",
        external=_HTTP_LIBRARIES,
        aliases=["http_proxy"],
        aliases_first=True,
        mask=mask_url_password,
        help="The proxy for requests to `http` URLs, in the same form as `HTTPS_PROXY`. The Outbound Connector's "
        "requests use `https` unless `TEAMS_SERVICE_URL` or a call's `serviceUrl` is an `http` URL. " + _PROXY_READ,
    ),
    Variable(
        name="ALL_PROXY",
        default="none",
        external=_HTTP_LIBRARIES,
        aliases=["all_proxy"],
        aliases_first=True,
        mask=mask_url_password,
        help="The proxy for requests whose scheme's own variable isn't set, in the same form as `HTTPS_PROXY`. "
        + _PROXY_READ,
    ),
    Variable(
        name="NO_PROXY",
        default="none",
        external=_HTTP_LIBRARIES,
        aliases=["no_proxy"],
        aliases_first=True,
        help="Hosts reached without a proxy: a comma-separated list of host names or domains (each with its "
        "subdomains) and IP addresses, or `*` for every host. " + _PROXY_READ,
    ),
    Variable(
        name="SSL_CERT_FILE",
        default="the system's",
        external="the Teams SDK (httpx2) and the Temporal SDK's core (rustls-native-certs)",
        help="A PEM file of the CA certificates to trust instead of the system's, for the Teams SDK's Bot Framework "
        "calls (httpx2, which then ignores `SSL_CERT_DIR`) and for a TLS connection to Temporal without "
        "`TEMPORAL_TLS_SERVER_CA_CERT_*`. MSAL's Entra token requests don't use it: see `REQUESTS_CA_BUNDLE`.",
    ),
    Variable(
        name="SSL_CERT_DIR",
        default="the system's",
        external="the Teams SDK (httpx2) and the Temporal SDK's core (rustls-native-certs)",
        help="A directory of CA certificates (with OpenSSL's hashed names) to trust instead of the system's, for the "
        "same connections as `SSL_CERT_FILE`: httpx2 reads it only when `SSL_CERT_FILE` is unset; the Temporal SDK "
        "reads both, and takes a `:`-separated list of directories. MSAL's Entra token requests don't use it.",
    ),
    Variable(
        name="REQUESTS_CA_BUNDLE",
        default="the certifi package's bundle",
        external="MSAL (requests)",
        aliases=["CURL_CA_BUNDLE"],
        help="A PEM file of the CA certificates to trust for MSAL's Microsoft Entra token requests, instead of the "
        "certifi package's bundle, which requests uses rather than the system's. The Teams SDK's Bot Framework calls "
        "and the connection to Temporal don't use it: see `SSL_CERT_FILE`.",
    ),
]

PROGRAM = Program(
    id="outbound",
    name="Outbound Connector",
    command="uv run nexus-connector-teams",
    sections=[
        Section(
            "Microsoft Entra app and bot",
            variables=[TENANT_ID, APP_ID, APP_PASSWORD, CLOUD, SERVICE_URL, OAUTH_URL],
        ),
        Section("Nexus", variables=[TASK_QUEUE]),
        Temporal(
            namespace=DEFAULT_NAMESPACE,
            namespace_help="The namespace the Outbound Connector runs in. The Nexus endpoint must target it and the "
            "task queue `NEXUS_TASK_QUEUE`. Unset or empty, and with no namespace in the profile, it is "
            f"`{DEFAULT_NAMESPACE}`, which all connectors share, kept apart by task queue. "
            "`default` is an ordinary name.",
            docs="See [Connecting to Temporal Cloud](#connecting-to-temporal-cloud).",
        ).section(),
        Section("Network", variables=NETWORK_VARIABLES),
        Section("Logging", variables=[LOG_LEVEL, LOG_FORMAT]),
    ],
)


@dataclass(frozen=True, slots=True)
class Settings:
    microsoft_tenant_id: str
    microsoft_app_id: str
    # Never shown: not in repr, so not in a log line or a traceback either.
    microsoft_app_password: str = field(repr=False)
    teams_service_url: str = DEFAULT_SERVICE_URL
    task_queue: str = DEFAULT_TASK_QUEUE
    cloud: CloudEnvironment = PUBLIC
    oauth_url: str = ""
    """"" for the cloud's Bot Framework token service."""
    log_level: int = LEVELS["info"]
    log_format: str = "text"

    @classmethod
    def from_env(cls, env: Env) -> Settings:
        """Checks every variable in env, then raises SettingsError (a ValueError) listing every
        problem, one per line."""
        values = PROGRAM.load(env)
        return cls(
            microsoft_tenant_id=TENANT_ID.value(values),
            microsoft_app_id=APP_ID.value(values),
            microsoft_app_password=APP_PASSWORD.value(values),
            teams_service_url=SERVICE_URL.value(values),
            task_queue=TASK_QUEUE.value(values),
            cloud=CLOUD.value(values),
            oauth_url=OAUTH_URL.value(values),
            log_level=LOG_LEVEL.value(values),
            log_format=LOG_FORMAT.value(values),
        )


def temporal_connect_config(env: Env) -> ClientConnectConfig:
    """Connect to Temporal like the temporal CLI, from env: TEMPORAL_ADDRESS, TEMPORAL_NAMESPACE,
    TEMPORAL_API_KEY, TEMPORAL_TLS_*, and the CLI's profile file. The namespace defaults to
    connectors when neither TEMPORAL_NAMESPACE nor the profile sets one."""
    config = ClientConfig.load_client_connect_config(override_env_vars=dict(env))
    config.setdefault("target_host", DEFAULT_TEMPORAL_ADDRESS)
    if not config.get("namespace"):
        config["namespace"] = DEFAULT_NAMESPACE
    return config
