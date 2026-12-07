"""End-to-end tests: a caller workflow in one namespace calls TeamsService through a Nexus
endpoint, and the Outbound Connector, in another namespace, starts the standalone activities that make
the (fake) Teams calls.

They start a local dev server with WorkflowEnvironment.start_local, using the temporal CLI on
the PATH when there is one, and skip with `-m "not e2e"`.
"""

from __future__ import annotations

import asyncio
import itertools
import shutil
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import AsyncExitStack, contextmanager
from datetime import timedelta
from typing import Any

import pytest
import pytest_asyncio
from nexusrpc import HandlerError, HandlerErrorType
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client, WorkflowFailureError
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError, NexusOperationError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from caller import ConversationWorkflow, RawOperationWorkflow, StreamWorkflow
from fakes import FakeTeams, fake_teams
from nexus_connector_teams.config import DEFAULT_NAMESPACE
from nexus_connector_teams.generated import teamsapi
from nexus_connector_teams.worker import new_workers

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio(loop_scope="module")]

CALLER_NAMESPACE = "teams-test"
CALLER_TASK_QUEUE = "teams-caller"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def env() -> AsyncIterator[WorkflowEnvironment]:
    env = await WorkflowEnvironment.start_local(
        namespace=DEFAULT_NAMESPACE,
        # The installed CLI if there is one (CI installs it), else the SDK downloads one.
        dev_server_existing_path=shutil.which("temporal"),
        dev_server_extra_args=[
            "--namespace",
            CALLER_NAMESPACE,
            # The operations complete through their standalone activities' completion callbacks.
            "--dynamic-config-value",
            "activity.enableCallbacks=true",
        ],
    )
    try:
        yield env
    finally:
        await env.shutdown()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def caller_client(env: WorkflowEnvironment) -> Client:
    return await Client.connect(env.client.service_client.config.target_host, namespace=CALLER_NAMESPACE)


class Connector:
    """One test's connector: a task queue, the endpoint that targets it, and its processes."""

    def __init__(self, env: WorkflowEnvironment) -> None:
        self.env = env
        self.task_queue = f"nexus-connector-teams-{uuid.uuid4()}"
        self.endpoint = f"teams-endpoint-{uuid.uuid4()}"
        self.stream_ids = itertools.count(1)

    def process(self) -> FakeTeams:
        """One connector process's fake Teams, with its own private stream queue."""
        return fake_teams(worker_task_queue=f"{self.task_queue}-stream-{uuid.uuid4().hex}", stream_ids=self.stream_ids)


@pytest_asyncio.fixture(loop_scope="module")
async def connector(env: WorkflowEnvironment) -> Connector:
    connector = Connector(env)
    await env.create_nexus_endpoint(connector.endpoint, connector.task_queue)
    return connector


async def run_processes(stack: AsyncExitStack, env: WorkflowEnvironment, connector: Connector, *teams: FakeTeams):
    for process in teams:
        # Each process has its own client, as separate processes would: the SDK refuses two
        # workers on one task queue through one client.
        client = await Client.connect(env.client.service_client.config.target_host, namespace=DEFAULT_NAMESPACE)
        for worker in new_workers(client, connector.task_queue, process.platform):
            await stack.enter_async_context(worker)


@contextmanager
def caller_worker(caller_client: Client) -> Iterator[Worker]:
    yield Worker(
        caller_client,
        task_queue=CALLER_TASK_QUEUE,
        workflows=[ConversationWorkflow, StreamWorkflow, RawOperationWorkflow],
    )


async def scheduled_operations(caller_client: Client, workflow_id: str) -> list[tuple[str, str]]:
    """Each Nexus operation the caller scheduled, as (operation, request ID)."""
    history = await caller_client.get_workflow_handle(workflow_id).fetch_history()
    return [
        (
            event.nexus_operation_scheduled_event_attributes.operation,
            event.nexus_operation_scheduled_event_attributes.request_id,
        )
        for event in history.events
        if event.event_type == EventType.EVENT_TYPE_NEXUS_OPERATION_SCHEDULED
    ]


async def test_every_operation_starts_its_activity_with_the_harness_options(
    env: WorkflowEnvironment, caller_client: Client, connector: Connector
) -> None:
    teams = connector.process()
    workflow_id = f"conversation-{uuid.uuid4()}"
    with caller_worker(caller_client) as caller:
        async with AsyncExitStack() as stack:
            await run_processes(stack, env, connector, teams)
            async with caller:
                handle = await caller_client.execute_workflow(
                    ConversationWorkflow.run,
                    connector.endpoint,
                    id=workflow_id,
                    task_queue=CALLER_TASK_QUEUE,
                    execution_timeout=timedelta(minutes=1),
                )

    # The handle names this process's private queue, and comes back to the caller unchanged.
    assert handle == teamsapi.StreamHandle(
        id="stream-1",
        conversation_id="conversation-1",
        transport_mode="native",
        task_queue=teams.platform.worker_task_queue,
    )

    # The Teams calls, with each operation's input.
    [stream] = teams.streams
    assert stream.reference.conversation.id == "conversation-1"
    assert stream.reference.activity_id == "message-1"
    assert stream.reference.user is not None
    assert stream.reference.user.id == "user-1"
    assert stream.reference.service_url == "https://tenant.test/teams/"
    assert [call[0] for call in stream.calls] == ["update", "emit", "close"]
    assert stream.calls[0] == ("update", "Thinking...")
    assert stream.calls[1][1].text == "hello"
    reply, prompt, update = teams.conversations.calls
    assert reply[0:3] == ("reply", "conversation-1", "message-1")
    assert reply[3].text == "Done"
    assert prompt[0:2] == ("create", "conversation-1")
    card = prompt[2].model_dump(by_alias=True, exclude_none=True)["attachments"][0]["content"]
    assert card["actions"][0]["data"] == {"s": "teams:conversation-1", "t": "tool-1", "n": "deploy", "a": True}
    assert update[0:3] == ("update", "conversation-1", "card-1")
    assert update[3].text == "Approved"

    # One standalone activity per operation, its ID from the Nexus request ID, with the
    # harness's options. updateStream and finishStream run on the stream's private queue.
    operations = await scheduled_operations(caller_client, workflow_id)
    assert [operation for operation, _ in operations] == [
        "beginStream",
        "updateStream",
        "finishStream",
        "postMessage",
        "postApprovalPrompt",
        "updateMessage",
    ]
    activity_types = {
        "beginStream": "BeginStream",
        "updateStream": "UpdateStream",
        "finishStream": "FinishStream",
        "postMessage": "PostMessage",
        "postApprovalPrompt": "PostApprovalPrompt",
        "updateMessage": "UpdateMessage",
    }
    for operation, request_id in operations:
        description = await env.client.get_activity_handle(f"teams-{operation}-{request_id}").describe()
        pinned = operation in ("updateStream", "finishStream")
        assert description.activity_type == activity_types[operation]
        assert description.task_queue == (teams.platform.worker_task_queue if pinned else connector.task_queue)
        # The server reports an unset timeout as 0.
        assert description.schedule_to_start_timeout == (timedelta(seconds=10) if pinned else timedelta(0))
        assert description.start_to_close_timeout == timedelta(minutes=5)
        assert description.retry_policy is not None
        assert description.retry_policy.maximum_attempts == 1


async def test_streams_stay_with_the_process_that_opened_them(
    env: WorkflowEnvironment, caller_client: Client, connector: Connector
) -> None:
    # Two Outbound Connector processes share its Nexus task queue, so either may open a stream.
    # Only the one that opened it holds it in memory and can update and finish it.
    first, second = connector.process(), connector.process()
    with caller_worker(caller_client) as caller:
        async with AsyncExitStack() as stack:
            await run_processes(stack, env, connector, first, second)
            async with caller:
                handles = await asyncio.gather(
                    *(
                        caller_client.execute_workflow(
                            StreamWorkflow.run,
                            connector.endpoint,
                            id=f"stream-{uuid.uuid4()}",
                            task_queue=CALLER_TASK_QUEUE,
                            execution_timeout=timedelta(minutes=1),
                        )
                        for _ in range(8)
                    )
                )

    for process in (first, second):
        for stream in process.streams:
            assert [call[0] for call in stream.calls] == ["update", "emit", "close"]
        assert not process.platform.streams
    owner = {stream.stream_id: process for process in (first, second) for stream in process.streams}
    for handle in handles:
        assert handle.task_queue == owner[handle.id].platform.worker_task_queue
    assert len(owner) == len(handles) == 8


async def caller_failure(
    env: WorkflowEnvironment, caller_client: Client, connector: Connector, operation: str, input: dict[str, Any]
) -> tuple[FakeTeams, BaseException | None]:
    teams = connector.process()
    with caller_worker(caller_client) as caller:
        async with AsyncExitStack() as stack:
            await run_processes(stack, env, connector, teams)
            async with caller:
                with pytest.raises(WorkflowFailureError) as error:
                    await caller_client.execute_workflow(
                        RawOperationWorkflow.run,
                        args=[connector.endpoint, operation, input],
                        id=f"raw-{uuid.uuid4()}",
                        task_queue=CALLER_TASK_QUEUE,
                        execution_timeout=timedelta(minutes=1),
                        retry_policy=RetryPolicy(maximum_attempts=1),
                    )
    assert isinstance(error.value.cause, NexusOperationError)
    return teams, error.value.cause.cause


def application_error(error: BaseException | None) -> ApplicationError:
    """The first ApplicationError in a cause chain."""
    while error is not None and not isinstance(error, ApplicationError):
        error = error.__cause__
    assert isinstance(error, ApplicationError), "no ApplicationError in the cause chain"
    return error


async def test_invalid_request_fails_the_operation_without_retrying(
    env: WorkflowEnvironment, caller_client: Client, connector: Connector
) -> None:
    teams, cause = await caller_failure(
        env, caller_client, connector, "postMessage", {"conversationId": "conversation-1", "text": "   "}
    )

    error = application_error(cause)
    assert error.type == "InvalidTeamsActivityInput"
    assert error.non_retryable
    assert "text is required" in error.message
    assert not teams.conversations.calls


async def test_input_outside_the_contract_is_refused_before_an_activity_starts(
    env: WorkflowEnvironment, caller_client: Client, connector: Connector
) -> None:
    teams, cause = await caller_failure(
        env, caller_client, connector, "updateMessage", {"conversationId": "conversation-1", "text": "resolved"}
    )

    assert isinstance(cause, HandlerError)
    assert cause.type == HandlerErrorType.BAD_REQUEST
    error = application_error(cause)
    assert error.type == "PayloadValidationError"
    # Across the wire the violations arrive as JSON objects.
    assert "messageId" in {violation["path"] for violation in error.details[0]}
    assert not teams.conversations.calls
