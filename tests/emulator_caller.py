"""Caller workflow for the emulator test. Kept separate so the workflow sandbox never sees
the test module's urllib/subprocess/socket imports."""

from __future__ import annotations

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from nexus_connector_teams.generated import teamsapi

CONVERSATION = "personal-chat-1"


@workflow.defn
class EmulatorWorkflow:
    """Exercises all 6 TeamsService operations; postApprovalPrompt failure is captured."""

    @workflow.run
    async def run(self, endpoint: str) -> dict[str, str]:
        teams = workflow.create_nexus_client(service=teamsapi.TeamsService, endpoint=endpoint)

        handle = await teams.execute_operation(
            teamsapi.TeamsService.begin_stream,
            teamsapi.BeginStreamInput(conversation_id=CONVERSATION, conversation_type="personal"),
        )

        await teams.execute_operation(
            teamsapi.TeamsService.update_stream,
            teamsapi.UpdateStreamInput(handle=handle, delta="Hello from the emulator test."),
        )

        await teams.execute_operation(
            teamsapi.TeamsService.finish_stream,
            teamsapi.FinishStreamInput(handle=handle),
        )

        await teams.execute_operation(
            teamsapi.TeamsService.post_message,
            teamsapi.PostMessageInput(conversation_id=CONVERSATION, text="Emulator test message."),
        )

        # postApprovalPrompt: Playground returns 202 with no message ID → expected failure
        approval_error = ""
        try:
            await teams.execute_operation(
                teamsapi.TeamsService.post_approval_prompt,
                teamsapi.PostApprovalPromptInput(
                    conversation_id=CONVERSATION,
                    tool_id="tool-emulator",
                    tool_name="deploy",
                    session_id="teams:" + CONVERSATION,
                ),
            )
        except Exception as e:  # noqa: BLE001
            # Walk the cause chain: NexusOperationError wraps the ApplicationError
            # whose message is "Teams activity response missing id".
            err: BaseException | None = e
            for _ in range(8):
                if err is None:
                    break
                approval_error = str(err)
                if "Teams activity response missing id" in approval_error:
                    break
                err = getattr(err, "cause", None) or getattr(err, "__cause__", None)

        await teams.execute_operation(
            teamsapi.TeamsService.update_message,
            teamsapi.UpdateMessageInput(
                conversation_id=CONVERSATION,
                message_id=handle.id,
                text="Replaced by updateMessage.",
            ),
        )

        return {"stream_id": handle.id, "approval_error": approval_error}
