"""The setup page's Temporal check. A port of the Go connectors' configui/temporal.go."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

from temporalio.api.operatorservice.v1 import ListNexusEndpointsRequest
from temporalio.api.workflowservice.v1 import DescribeNamespaceRequest
from temporalio.client import Client
from temporalio.envconfig import ClientConfig, ClientConfigProfile, DataSource
from temporalio.service import RPCError, RPCStatusCode

from ..settings import (
    TEMPORAL_CONFIG_FILE_ENV_VAR,
    TEMPORAL_GRPC_META_PREFIX,
    TEMPORAL_PROFILE_ENV_VAR,
    Env,
    Program,
    get,
)
from .program import Check, ConfigProgram

TEMPORAL_TIMEOUT_SECONDS = 10.0
"""Bounds the Temporal check: connecting, finding the namespace and the endpoints."""


def _q(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def _describe(e: BaseException) -> str:
    return str(e) or type(e).__name__


async def check_temporal(p: ConfigProgram, env: Env, limit_seconds: float) -> Check:
    """Connects to Temporal with the client configuration p loads from env, as the program would,
    checks that the namespace exists, and, if p has a task queue, that a Nexus endpoint targets the
    namespace and task queue."""
    c = Check("Temporal")
    assert p.client_config is not None
    try:
        config = p.client_config(env)
    except Exception as e:
        c.problems.append(f"Failed to load Temporal client configuration: {_describe(e)}")
        return c
    c.passed.append(profile_summary(profile_of(env, p.settings)))
    address = config.get("target_host", "")

    loop = asyncio.get_running_loop()
    deadline = loop.time() + limit_seconds

    def remaining() -> float:
        return max(deadline - loop.time(), 0.001)

    try:
        client = await asyncio.wait_for(Client.connect(**config), remaining())
    except Exception as e:
        c.problems.append(f"Failed to connect to Temporal at {address}: {_describe(e)}")
        return c
    c.passed.append(f"Connected to Temporal at {address}.")

    ns = client.namespace
    try:
        await client.workflow_service.describe_namespace(
            DescribeNamespaceRequest(namespace=ns), timeout=timedelta(seconds=remaining())
        )
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            c.problems.append(
                f"Namespace {_q(ns)} doesn't exist. Create it, or set TEMPORAL_NAMESPACE to one that does. "
                f"On a dev server: temporal operator namespace create --namespace {ns}"
            )
        else:
            c.problems.append(f"Couldn't find namespace {_q(ns)}: {_describe(e)}")
        return c
    except Exception as e:
        c.problems.append(f"Couldn't find namespace {_q(ns)}: {_describe(e)}")
        return c
    c.passed.append(f"Namespace {_q(ns)} exists.")

    if p.task_queue is None:
        return c
    task_queue = p.task_queue(env)
    try:
        names = await endpoints_targeting(client, ns, task_queue, remaining)
    except Exception as e:
        c.warnings.append(
            f"Couldn't list Nexus endpoints to check that one targets namespace {_q(ns)} and task queue "
            f"{_q(task_queue)}: {_describe(e)}. On Temporal Cloud, check in the Cloud UI or with tcld."
        )
        return c
    if not names:
        create = (
            f"temporal operator nexus endpoint create --name {p.endpoint_name} --target-namespace {ns} "
            f"--target-task-queue {task_queue}"
        )
        if p.endpoint_description_file:
            create += f" --description-file {p.endpoint_description_file}"
        c.problems.append(
            f"No Nexus endpoint targets namespace {_q(ns)} and task queue {_q(task_queue)}, so no caller can reach "
            f"the program. Create one (a dev server forgets them when it restarts): {create}"
        )
    for name in names:
        c.passed.append(f"Nexus endpoint {_q(name)} targets namespace {_q(ns)} and task queue {_q(task_queue)}.")
    return c


async def endpoints_targeting(
    client: Client, namespace: str, task_queue: str, remaining: Callable[[], float]
) -> list[str]:
    """The names of the Nexus endpoints whose target is a worker on namespace and task_queue."""
    names: list[str] = []
    token = b""
    while True:
        resp = await client.operator_service.list_nexus_endpoints(
            ListNexusEndpointsRequest(page_size=100, next_page_token=token), timeout=timedelta(seconds=remaining())
        )
        for e in resp.endpoints:
            worker = e.spec.target.worker
            if worker.namespace == namespace and worker.task_queue == task_queue:
                names.append(e.spec.name)
        token = resp.next_page_token
        if not token:
            return names


DEFAULT_PROFILE = "default"


def default_config_file_path(env: Env) -> str:
    """The profile file envconfig reads when TEMPORAL_CONFIG_FILE is unset or empty:
    temporalio/temporal.toml in the user's config directory, as the Temporal SDK's core finds it
    (Rust's dirs::config_dir), from env's HOME, XDG_CONFIG_HOME or APPDATA. "" if there is none."""
    if sys.platform == "win32":
        base = get(env, "APPDATA")
    else:
        home = get(env, "HOME") or _passwd_home()
        if not home:
            return ""
        if sys.platform == "darwin":
            base = os.path.join(home, "Library", "Application Support")
        else:
            xdg = get(env, "XDG_CONFIG_HOME")
            base = xdg if os.path.isabs(xdg) else os.path.join(home, ".config")
    return os.path.join(base, "temporalio", "temporal.toml") if base else ""


def _passwd_home() -> str:
    try:
        import pwd

        return pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError, AttributeError):
        return ""


def describe_profile(env: Env, programs: Sequence[ConfigProgram]) -> dict[str, Any] | None:
    """The Temporal profile file and profile env selects, as envconfig reads them, and the
    variables they stand in for: a variable that is set overrides the file. None if none of
    programs connects to Temporal. Secrets are those of the first program that connects, shown
    only as set. The page's JSON "temporalProfile", as the Go page's."""
    p = next((pr.settings for pr in programs if pr.client_config is not None), None)
    return None if p is None else profile_of(env, p)


def profile_of(env: Env, p: Program) -> dict[str, Any]:
    """describe_profile for p, which connects to Temporal."""
    # As envconfig chooses them: empty is unset.
    out: dict[str, Any] = {
        "file": get(env, TEMPORAL_CONFIG_FILE_ENV_VAR) or default_config_file_path(env),
        "profile": get(env, TEMPORAL_PROFILE_ENV_VAR) or DEFAULT_PROFILE,
        "variable": TEMPORAL_CONFIG_FILE_ENV_VAR,
        "exists": False,
        "found": False,
        "error": "",
        "values": {},
        "secretsSet": {},
    }
    if not out["file"]:
        return out
    out["exists"] = os.path.exists(out["file"])
    try:
        conf = ClientConfig.load(config_source=Path(out["file"]))
    except Exception as e:
        out["error"] = str(e)
        return out
    prof = conf.profiles.get(out["profile"])
    if prof is None:
        return out
    out["found"] = True
    for name, value in profile_variables(prof).items():
        if not value:
            continue
        if p.is_secret(name):
            out["secretsSet"][name] = True
        else:
            out["values"][name] = value
    return out


def profile_summary(pj: Mapping[str, Any]) -> str:
    """Says, for the Temporal check, which profile was read and what it set."""
    file, profile = pj["file"], pj["profile"]
    if not file:
        return "No Temporal profile file (no user config directory): only the TEMPORAL_* variables apply."
    if pj["error"]:
        return f"Couldn't read the Temporal profile file {file}: {pj['error']}"
    if not pj["exists"]:
        return f"No Temporal profile file at {file}: only the TEMPORAL_* variables apply."
    if not pj["found"]:
        return f"The Temporal profile file {file} has no profile {_q(profile)}: only the TEMPORAL_* variables apply."
    names = sorted([*pj["values"], *pj["secretsSet"]])
    if not names:
        return f"Read profile {_q(profile)} from {file}; it sets nothing."
    return (
        f"Read profile {_q(profile)} from {file}; it sets {', '.join(names)}, each overridden by its variable if set."
    )


def profile_variables(prof: ClientConfigProfile) -> dict[str, str]:
    """prof's settings by the variable envconfig overrides each with, as the variable would set
    them. A setting it doesn't have is ""."""
    out = {
        "TEMPORAL_ADDRESS": prof.address or "",
        "TEMPORAL_NAMESPACE": prof.namespace or "",
        "TEMPORAL_API_KEY": prof.api_key or "",
    }
    if (tls := prof.tls) is not None:
        out["TEMPORAL_TLS"] = "false" if tls.disabled is True else "true"
        out.update(_source("TEMPORAL_TLS_CLIENT_CERT", tls.client_cert))
        out.update(_source("TEMPORAL_TLS_CLIENT_KEY", tls.client_private_key))
        out.update(_source("TEMPORAL_TLS_SERVER_CA_CERT", tls.server_root_ca_cert))
        out["TEMPORAL_TLS_SERVER_NAME"] = tls.server_name or ""
    for key, value in prof.grpc_meta.items():
        # The variable for header x-tenant is TEMPORAL_GRPC_META_X_TENANT.
        out[TEMPORAL_GRPC_META_PREFIX + key.replace("-", "_").upper()] = value
    return out


def _source(prefix: str, source: DataSource | None) -> dict[str, str]:
    """A TLS file's setting as its _PATH or _DATA variable."""
    if isinstance(source, Path):
        return {prefix + "_PATH": str(source)}
    if isinstance(source, bytes):
        return {prefix + "_DATA": source.decode(errors="replace")}
    if isinstance(source, str):
        return {prefix + "_DATA": source}
    return {}
