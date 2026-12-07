"""Caller workflows for the end-to-end tests. They stand in for an application in another
namespace that reaches Teams only through the Nexus endpoint. Kept apart from the Outbound
Connector's code so the workflow sandbox never imports the Teams SDK."""

from __future__ import annotations

from typing import Any

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from nexus_connector_teams.generated import teamsapi


@workflow.defn
class ConversationWorkflow:
    """Streams a reply, then posts a message, an approval card, and the card's update: every
    operation once, in the order the agent harness uses them."""

    @workflow.run
    async def run(self, endpoint: str) -> teamsapi.StreamHandle:
        teams = workflow.create_nexus_client(service=teamsapi.TeamsService, endpoint=endpoint)
        handle = await teams.execute_operation(
            teamsapi.TeamsService.begin_stream,
            teamsapi.BeginStreamInput(
                conversation_id="conversation-1",
                conversation_type="personal",
                service_url="https://tenant.test/teams/",
                sender_id="user-1",
                thread_id="message-1",
            ),
        )
        await teams.execute_operation(
            teamsapi.TeamsService.update_stream, teamsapi.UpdateStreamInput(handle=handle, delta="hello")
        )
        await teams.execute_operation(teamsapi.TeamsService.finish_stream, teamsapi.FinishStreamInput(handle=handle))
        await teams.execute_operation(
            teamsapi.TeamsService.post_message,
            teamsapi.PostMessageInput(conversation_id="conversation-1", text="Done", thread_id="message-1"),
        )
        await teams.execute_operation(
            teamsapi.TeamsService.post_approval_prompt,
            teamsapi.PostApprovalPromptInput(
                conversation_id="conversation-1",
                tool_id="tool-1",
                tool_name="deploy",
                tool_input='{"environment":"prod"}',
                session_id="teams:conversation-1",
            ),
        )
        await teams.execute_operation(
            teamsapi.TeamsService.update_message,
            teamsapi.UpdateMessageInput(conversation_id="conversation-1", message_id="card-1", text="Approved"),
        )
        return handle


@workflow.defn
class StreamWorkflow:
    """Opens, appends to, and closes one stream."""

    @workflow.run
    async def run(self, endpoint: str) -> teamsapi.StreamHandle:
        teams = workflow.create_nexus_client(service=teamsapi.TeamsService, endpoint=endpoint)
        handle = await teams.execute_operation(
            teamsapi.TeamsService.begin_stream, teamsapi.BeginStreamInput(conversation_id="conversation-1")
        )
        await teams.execute_operation(
            teamsapi.TeamsService.update_stream, teamsapi.UpdateStreamInput(handle=handle, delta="hello")
        )
        await teams.execute_operation(teamsapi.TeamsService.finish_stream, teamsapi.FinishStreamInput(handle=handle))
        return handle


@workflow.defn
class RawOperationWorkflow:
    """Calls one operation with a JSON object, as a caller without the generated types would."""

    @workflow.run
    async def run(self, endpoint: str, operation: str, input: dict[str, Any]) -> None:
        teams = workflow.create_nexus_client(service="TeamsService", endpoint=endpoint)
        await teams.execute_operation(operation, input)
