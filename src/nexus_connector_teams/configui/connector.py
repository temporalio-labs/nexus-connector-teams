"""What the setup page knows about this repo's connector: its programs and the checks particular to
it. The variables themselves come from config.PROGRAM. The rest of configui is generic.

The Outbound Connector check gets a Bot Framework token the way the Outbound Connector's Bot
Framework calls do: it builds the Teams platform with `teams.new_platform`, as the Outbound
Connector does, and asks it for a token with `teams.bot_token`, so the request goes App,
TokenManager, MSAL, with the page's cloud. It builds no HTTP client, MSAL application or Teams SDK object of its own;
tests/test_configui_ownclient.py fails if it does.

The Teams SDK reports a refused token request as a ValueError holding only MSAL's error name,
such as "invalid_client", and logs Entra's error_description, which has the AADSTS code; so the
check reads the TokenManager's error log lines while it runs. MSAL reports an unknown tenant from
its authority validation, as a ValueError whose context holds the OIDC discovery response.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field

from ..config import PROGRAM, TASK_QUEUE, Settings, temporal_connect_config
from ..settings import Env
from ..teams import bot_token, new_platform
from .program import Check, ConfigProgram

PAGE_TITLE = "Teams connector setup"

ENTRA_TIMEOUT_SECONDS = 10.0

TOKEN_MANAGER_LOGGER = "microsoft_teams.apps.token_manager"
"""Where the Teams SDK's TokenManager logs Entra's error_description for a refused request."""

_AADSTS = re.compile(r"AADSTS(\d+)")
_OVERVIEW = "from the app registration's Overview page in the Entra admin center"


def programs() -> list[ConfigProgram]:
    """The repo's programs."""

    async def check(env: Env, fields: Mapping[str, str]) -> Check:
        return await check_connector(env)

    return [
        ConfigProgram(
            settings=PROGRAM,
            client_config=temporal_connect_config,
            task_queue=TASK_QUEUE.get,
            endpoint_name="teams-endpoint",
            endpoint_description_file="./endpoint-description.md",
            check=check,
        )
    ]


async def check_connector(env: Env) -> Check:
    """Loads the settings from env as the Outbound Connector does, then gets a Bot Framework token
    with them through the Teams SDK, as the Outbound Connector's calls do."""
    c = Check("Outbound Connector")
    try:
        settings = Settings.from_env(env)
    except ValueError:
        c.skipped = "Fix the settings first."
        return c
    tenant, app_id = settings.microsoft_tenant_id, settings.microsoft_app_id
    login = settings.cloud.login_endpoint
    try:
        result = await asyncio.wait_for(asyncio.to_thread(get_token, settings), ENTRA_TIMEOUT_SECONDS)
    except TimeoutError:
        c.problems.append(f"Microsoft Entra at {login} didn't answer within {ENTRA_TIMEOUT_SECONDS:g} seconds.")
        return c
    if result.error is not None:
        c.problems.append(token_problem(result.error, result.logged, login, tenant, app_id))
    elif not result.token:
        c.problems.append(f"The Teams SDK got no Bot Framework token for app {app_id} in tenant {tenant}.")
    else:
        c.passed.append(
            f"Microsoft Entra gave app {app_id} in tenant {tenant} a Bot Framework token through the Teams SDK, as "
            "the Outbound Connector gets one, so the tenant ID, app ID and password are right."
        )
    return c


@dataclass
class TokenResult:
    token: bool = False
    error: BaseException | None = None
    logged: list[str] = field(default_factory=list)
    """The TokenManager's error log lines while it ran: Entra's error_description, for a refusal."""


class _Capture(logging.Handler):
    """Keeps the error lines logged on the thread that made it."""

    def __init__(self, into: list[str]) -> None:
        super().__init__(logging.ERROR)
        self.thread = threading.get_ident()
        self.into = into

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread == self.thread:
            self.into.append(record.getMessage())


def get_token(settings: Settings) -> TokenResult:
    """Builds the platform for settings, as the Outbound Connector does, and gets a Bot Framework token from it,
    on its own event loop: MSAL validates the authority without yielding, so this runs in a thread
    the caller can stop waiting for."""
    result = TokenResult()
    capture = _Capture(result.logged)
    logger = logging.getLogger(TOKEN_MANAGER_LOGGER)
    logger.addHandler(capture)
    try:
        # The Test runs no worker, so the platform's stream queue is never polled.
        platform = new_platform(settings, worker_task_queue="")
        result.token = bool(asyncio.run(bot_token(platform)))
    except Exception as e:
        result.error = e
    finally:
        logger.removeHandler(capture)
    return result


def token_problem(error: BaseException, logged: list[str], login: str, tenant: str, app_id: str) -> str:
    """What the Teams SDK's or MSAL's error means, naming the variable to fix. It never holds the
    password: Entra doesn't echo it, and the page redacts it anyway."""
    if isinstance(error, OSError):  # requests' ConnectionError, ProxyError, Timeout, ...
        return f"Couldn't reach Microsoft Entra at {login}: {str(error) or type(error).__name__}"
    chain = _chain(error)
    discovery = next((str(e) for e in chain if str(e).startswith("OIDC Discovery failed")), "")
    texts = [*logged, discovery, *(str(e) for e in chain)]
    code = next((int(m.group(1)) for t in texts if (m := _AADSTS.search(t))), None)
    if code == 90002:
        return (
            f'MICROSOFT_TENANT_ID: Microsoft Entra has no tenant "{tenant}" (AADSTS90002). '
            f"Use the Directory (tenant) ID {_OVERVIEW}."
        )
    if code == 900023:
        return (
            f'MICROSOFT_TENANT_ID: "{tenant}" isn\'t a tenant ID or domain (AADSTS900023). '
            f"Use the Directory (tenant) ID {_OVERVIEW}."
        )
    if code == 700016:
        return (
            f'MICROSOFT_APP_ID: tenant "{tenant}" has no app "{app_id}" (AADSTS700016). Use the Application '
            f"(client) ID {_OVERVIEW}, and check that MICROSOFT_TENANT_ID is the app's tenant."
        )
    if code == 7000215:
        return (
            "MICROSOFT_APP_PASSWORD: Microsoft Entra refused it as the app's client secret (AADSTS7000215). "
            "Use the secret's Value, not its Secret ID, from the app registration's Certificates & secrets; "
            "if you no longer have it, add a new client secret."
        )
    if code == 7000222:
        return (
            "MICROSOFT_APP_PASSWORD: the client secret has expired (AADSTS7000222). Add a new one under the app "
            "registration's Certificates & secrets."
        )
    if discovery:
        return (
            f'MICROSOFT_TENANT_ID: Microsoft Entra at {login} couldn\'t find tenant "{tenant}": '
            f"{_discovery_description(discovery) or str(error)}"
        )
    description = next((line for line in logged if "Could not acquire" not in line), "") or str(error)
    # Entra appends trace and correlation IDs, which say nothing to the reader.
    description = description.split(" Trace ID:", 1)[0] or type(error).__name__
    return f"Microsoft Entra refused the token request for app {app_id} in tenant {tenant}: {description}"


def _chain(error: BaseException) -> list[BaseException]:
    """error and the exceptions it was raised from or while handling."""
    out: list[BaseException] = []
    e: BaseException | None = error
    while e is not None and e not in out:
        out.append(e)
        e = e.__cause__ or e.__context__
    return out


def _discovery_description(discovery: str) -> str:
    """Entra's error_description in MSAL's "OIDC Discovery failed on <url>. HTTP status: <n>, Error:
    <body>", without its trace IDs, or ""."""
    _, sep, body = discovery.partition(", Error: ")
    try:
        description = json.loads(body).get("error_description", "") if sep else ""
    except (ValueError, AttributeError):
        return ""
    return description.split(" Trace ID:", 1)[0] if isinstance(description, str) else ""
