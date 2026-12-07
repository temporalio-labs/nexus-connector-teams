"""The TeamsService Nexus service. Each operation starts one standalone activity and completes
when it does."""

from __future__ import annotations

from datetime import timedelta

from nexusrpc.handler import service_handler
from temporalio import nexus
from temporalio.common import ActivityIDConflictPolicy, ActivityIDReusePolicy, RetryPolicy

from .activities import TeamsActivities
from .generated import teamsapi

# The activity options the agent harness used when it called these activities directly
# (teams/cmd/worker/main.go): Teams calls may wait inside an attempt to honor Retry-After, and
# are not retried.
START_TO_CLOSE_TIMEOUT = timedelta(minutes=5)
RETRY_POLICY = RetryPolicy(maximum_attempts=1)

# How long updateStream and finishStream wait for the process that holds the stream to pick
# them up. That process may be gone, and then nothing else can serve them.
PINNED_SCHEDULE_TO_START_TIMEOUT = timedelta(seconds=10)


def activity_id(operation: str, ctx: nexus.TemporalStartOperationContext) -> str:
    """The activity behind one operation. It comes from the Nexus request ID, so a retried
    start of the same operation reaches the same activity rather than calling Teams again."""
    return f"teams-{operation}-{ctx.request_id}"


@service_handler(service=teamsapi.TeamsService)
class TeamsServiceHandler:
    """Serves TeamsService. beginStream, postMessage, postApprovalPrompt, and updateMessage
    run on the Outbound Connector's shared Nexus task queue. updateStream and finishStream run on the task
    queue in the stream handle: the private queue of the process that opened the stream, which
    holds the Teams SDK stream in memory."""

    def __init__(self, activities: TeamsActivities) -> None:
        self.activities = activities

    @nexus.temporal_operation
    async def begin_stream(
        self,
        ctx: nexus.TemporalStartOperationContext,
        client: nexus.TemporalNexusClient,
        input: teamsapi.BeginStreamInput,
    ) -> nexus.TemporalOperationResult[teamsapi.StreamHandle]:
        return await client.start_activity(
            self.activities.begin_stream,
            input,
            id=activity_id("beginStream", ctx),
            start_to_close_timeout=START_TO_CLOSE_TIMEOUT,
            retry_policy=RETRY_POLICY,
            id_conflict_policy=ActivityIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=ActivityIDReusePolicy.REJECT_DUPLICATE,
        )

    @nexus.temporal_operation
    async def update_stream(
        self,
        ctx: nexus.TemporalStartOperationContext,
        client: nexus.TemporalNexusClient,
        input: teamsapi.UpdateStreamInput,
    ) -> nexus.TemporalOperationResult[None]:
        return await client.start_activity(
            self.activities.update_stream,
            input,
            id=activity_id("updateStream", ctx),
            task_queue=input.handle.task_queue,
            schedule_to_start_timeout=PINNED_SCHEDULE_TO_START_TIMEOUT,
            start_to_close_timeout=START_TO_CLOSE_TIMEOUT,
            retry_policy=RETRY_POLICY,
            id_conflict_policy=ActivityIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=ActivityIDReusePolicy.REJECT_DUPLICATE,
        )

    @nexus.temporal_operation
    async def finish_stream(
        self,
        ctx: nexus.TemporalStartOperationContext,
        client: nexus.TemporalNexusClient,
        input: teamsapi.FinishStreamInput,
    ) -> nexus.TemporalOperationResult[None]:
        return await client.start_activity(
            self.activities.finish_stream,
            input,
            id=activity_id("finishStream", ctx),
            task_queue=input.handle.task_queue,
            schedule_to_start_timeout=PINNED_SCHEDULE_TO_START_TIMEOUT,
            start_to_close_timeout=START_TO_CLOSE_TIMEOUT,
            retry_policy=RETRY_POLICY,
            id_conflict_policy=ActivityIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=ActivityIDReusePolicy.REJECT_DUPLICATE,
        )

    @nexus.temporal_operation
    async def post_message(
        self,
        ctx: nexus.TemporalStartOperationContext,
        client: nexus.TemporalNexusClient,
        input: teamsapi.PostMessageInput,
    ) -> nexus.TemporalOperationResult[None]:
        return await client.start_activity(
            self.activities.post_message,
            input,
            id=activity_id("postMessage", ctx),
            start_to_close_timeout=START_TO_CLOSE_TIMEOUT,
            retry_policy=RETRY_POLICY,
            id_conflict_policy=ActivityIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=ActivityIDReusePolicy.REJECT_DUPLICATE,
        )

    @nexus.temporal_operation
    async def post_approval_prompt(
        self,
        ctx: nexus.TemporalStartOperationContext,
        client: nexus.TemporalNexusClient,
        input: teamsapi.PostApprovalPromptInput,
    ) -> nexus.TemporalOperationResult[None]:
        return await client.start_activity(
            self.activities.post_approval_prompt,
            input,
            id=activity_id("postApprovalPrompt", ctx),
            start_to_close_timeout=START_TO_CLOSE_TIMEOUT,
            retry_policy=RETRY_POLICY,
            id_conflict_policy=ActivityIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=ActivityIDReusePolicy.REJECT_DUPLICATE,
        )

    @nexus.temporal_operation
    async def update_message(
        self,
        ctx: nexus.TemporalStartOperationContext,
        client: nexus.TemporalNexusClient,
        input: teamsapi.UpdateMessageInput,
    ) -> nexus.TemporalOperationResult[None]:
        return await client.start_activity(
            self.activities.update_message,
            input,
            id=activity_id("updateMessage", ctx),
            start_to_close_timeout=START_TO_CLOSE_TIMEOUT,
            retry_policy=RETRY_POLICY,
            id_conflict_policy=ActivityIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=ActivityIDReusePolicy.REJECT_DUPLICATE,
        )
