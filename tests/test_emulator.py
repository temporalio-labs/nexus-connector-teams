"""Emulator test: runs every TeamsService operation against the Microsoft 365 Agents Playground.

Skip conditions (skipped, not a failure):
  - TEAMS_EMULATOR is not "1"
  - npx is not on the PATH

postApprovalPrompt is expected to FAIL: the Playground returns 202 with no message ID, so the
connector raises "Teams activity response missing id". The test asserts that specific failure.

Run:
    TEAMS_EMULATOR=1 uv run pytest tests/test_emulator.py -v
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import time
import urllib.request
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import AsyncExitStack

import pytest
import pytest_asyncio
from emulator_caller import CONVERSATION, EmulatorWorkflow
from microsoft_teams.api import ApiClient
from microsoft_teams.api.clients.api_client_settings import ApiClientSettings
from microsoft_teams.apps import App
from temporalio.client import Client
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from nexus_connector_teams.config import DEFAULT_NAMESPACE
from nexus_connector_teams.platform import TeamsPlatform
from nexus_connector_teams.worker import new_workers, stream_task_queue

EMULATOR_PACKAGE = "@microsoft/m365agentsplayground@0.2.30"
CALLER_NS = "emulator-test"

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio(loop_scope="module")]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", 0))
        return s.getsockname()[1]


def _emulator_platform(service_url: str, task_queue: str) -> TeamsPlatform:
    api_settings = ApiClientSettings()
    app = App(service_url=service_url)  # no Entra credentials; emulator needs no auth

    def api_factory(url: str) -> ApiClient:
        return ApiClient(url, app.api.http, api_settings, cloud=app.cloud)

    return TeamsPlatform(
        app_id="playground-bot",
        default_service_url=service_url,
        api_factory=api_factory,
        worker_task_queue=stream_task_queue(task_queue),
        app=app,
    )


@pytest.fixture(scope="module")
def emulator_service_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Starts the M365 Agents Playground, yields its /_connector URL, always terminates."""
    if os.environ.get("TEAMS_EMULATOR") != "1":
        pytest.skip("TEAMS_EMULATOR=1 not set")
    if not shutil.which("npx"):
        pytest.skip("npx not on PATH")

    port = _free_port()
    # The Playground writes devTools/ into its working directory: keep it out of the repo.
    workdir = tmp_path_factory.mktemp("emulator")
    log_path = workdir / "emulator.log"
    log = log_path.open("wb")
    proc = subprocess.Popen(
        [
            "npx",
            "--yes",
            EMULATOR_PACKAGE,
            "start",
            "-e",
            "http://127.0.0.1:1/api/messages",  # bot inbound URL; unused (outbound-only)
            "-c",
            "msteams",
            "--conversation-id",
            CONVERSATION,
            "-p",
            str(port),
            "--disable-telemetry",
        ],
        cwd=workdir,
        # Written to a file, not a pipe nobody reads, which could fill and stall the emulator.
        stdout=log,
        stderr=subprocess.STDOUT,
        # Its own process group, so stopping it also stops the node process npx starts.
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/_debug/ping", timeout=2)
                break
            except OSError:
                if proc.poll() is not None:
                    raise RuntimeError(
                        f"Emulator exited early with code {proc.returncode}:\n{log_path.read_text(errors='replace')}"
                    ) from None
                time.sleep(0.5)
        else:
            raise TimeoutError(
                f"Emulator on port {port} did not become ready within 60s:\n{log_path.read_text(errors='replace')}"
            )
        yield f"http://127.0.0.1:{port}/_connector"
    finally:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        log.close()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def env() -> AsyncIterator[WorkflowEnvironment]:
    e = await WorkflowEnvironment.start_local(
        namespace=DEFAULT_NAMESPACE,
        dev_server_existing_path=shutil.which("temporal"),
        dev_server_extra_args=[
            "--namespace",
            CALLER_NS,
            "--dynamic-config-value",
            "activity.enableCallbacks=true",
        ],
    )
    try:
        yield e
    finally:
        await e.shutdown()


@pytest.mark.asyncio(loop_scope="module")
async def test_emulator_all_operations(emulator_service_url: str, env: WorkflowEnvironment) -> None:
    """Runs all 6 operations against the emulator; postApprovalPrompt is expected to fail."""
    task_queue = f"nexus-connector-teams-{uuid.uuid4().hex[:8]}"
    endpoint = f"emulator-endpoint-{uuid.uuid4().hex[:8]}"
    caller_tq = f"emulator-caller-{uuid.uuid4().hex[:8]}"

    await env.create_nexus_endpoint(endpoint, task_queue)
    target = env.client.service_client.config.target_host
    connector_client = await Client.connect(target, namespace=DEFAULT_NAMESPACE)
    caller_client = await Client.connect(target, namespace=CALLER_NS)

    platform = _emulator_platform(emulator_service_url, task_queue)
    assert platform.app is not None
    await platform.app.initialize()

    async with AsyncExitStack() as stack:
        for w in new_workers(connector_client, task_queue, platform):
            await stack.enter_async_context(w)
        await stack.enter_async_context(Worker(caller_client, task_queue=caller_tq, workflows=[EmulatorWorkflow]))

        result = await caller_client.execute_workflow(
            EmulatorWorkflow.run,
            endpoint,
            id=f"emulator-{uuid.uuid4().hex[:8]}",
            task_queue=caller_tq,
        )

    assert result["stream_id"], "beginStream must return a valid message ID"
    # postApprovalPrompt must fail because the Playground returns 202 with no message ID
    assert "Teams activity response missing id" in result["approval_error"], (
        f"Expected postApprovalPrompt to fail with 'Teams activity response missing id', "
        f"got: {result['approval_error']!r}"
    )
