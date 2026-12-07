"""The activities that make the Teams calls. Each Nexus operation starts one of them."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from temporalio import activity
from temporalio.exceptions import ApplicationError

from .contracts import (
    ApprovalPrompt,
    BeginStream,
    ContractError,
    FinishStream,
    UpdateMessage,
    UpdateStream,
    post_message_metadata,
)
from .generated import teamsapi
from .platform import TeamsPlatform

INVALID_INPUT_ERROR_TYPE = "InvalidTeamsActivityInput"


@contextmanager
def _refuse_invalid_input() -> Iterator[None]:
    """Turn a ContractError into a non-retryable ApplicationError with a stable type."""
    try:
        yield
    except ContractError as error:
        raise ApplicationError(str(error), type=INVALID_INPUT_ERROR_TYPE, non_retryable=True) from error


class TeamsActivities:
    def __init__(self, platform: TeamsPlatform) -> None:
        self.platform = platform

    @activity.defn(name="BeginStream")
    async def begin_stream(self, input: teamsapi.BeginStreamInput) -> teamsapi.StreamHandle:
        with _refuse_invalid_input():
            handle = await self.platform.begin_stream(BeginStream.from_model(input))
        return handle.to_model()

    @activity.defn(name="UpdateStream")
    async def update_stream(self, input: teamsapi.UpdateStreamInput) -> None:
        with _refuse_invalid_input():
            await self.platform.update_stream(UpdateStream.from_model(input))

    @activity.defn(name="FinishStream")
    async def finish_stream(self, input: teamsapi.FinishStreamInput) -> None:
        with _refuse_invalid_input():
            await self.platform.finish_stream(FinishStream.from_model(input))

    @activity.defn(name="PostMessage")
    async def post_message(self, input: teamsapi.PostMessageInput) -> None:
        with _refuse_invalid_input():
            await self.platform.post_message(post_message_metadata(input))

    @activity.defn(name="PostApprovalPrompt")
    async def post_approval_prompt(self, input: teamsapi.PostApprovalPromptInput) -> None:
        with _refuse_invalid_input():
            await self.platform.post_approval_prompt(ApprovalPrompt.from_model(input))

    @activity.defn(name="UpdateMessage")
    async def update_message(self, input: teamsapi.UpdateMessageInput) -> None:
        with _refuse_invalid_input():
            await self.platform.update_message(UpdateMessage.from_model(input))
