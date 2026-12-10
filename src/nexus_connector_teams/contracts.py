"""The platform's view of each operation's input, built from the generated contract types.

`clients/teams.nexusrpc.yaml` is the contract. Its generated types (`generated/teamsapi`) check every
field when a payload is decoded, so these classes only fill in the defaults the platform expects:
an optional string the caller left out becomes "".
"""

from __future__ import annotations

from dataclasses import dataclass

from .generated import teamsapi


class ContractError(ValueError):
    """Raised when a request is valid JSON for the contract but can't be carried out as asked."""


@dataclass(frozen=True, slots=True)
class TextMetadata:
    """Where a message goes, and its text."""

    sender_id: str
    conversation_id: str
    thread_id: str
    text: str
    service_url: str
    channel_id: str


@dataclass(frozen=True, slots=True)
class StreamHandle:
    id: str
    conversation_id: str
    transport_mode: str
    task_queue: str

    @classmethod
    def from_model(cls, model: teamsapi.StreamHandle) -> StreamHandle:
        return cls(
            id=model.id,
            conversation_id=model.conversation_id,
            transport_mode=model.transport_mode,
            task_queue=model.task_queue,
        )

    def to_model(self) -> teamsapi.StreamHandle:
        return teamsapi.StreamHandle(
            id=self.id,
            conversation_id=self.conversation_id,
            transport_mode=self.transport_mode,
            task_queue=self.task_queue,
        )


@dataclass(frozen=True, slots=True)
class BeginStream:
    metadata: TextMetadata
    conversation_type: str

    @classmethod
    def from_model(cls, model: teamsapi.BeginStreamInput) -> BeginStream:
        return cls(
            metadata=TextMetadata(
                sender_id=model.sender_id or "",
                conversation_id=model.conversation_id,
                thread_id=model.thread_id or "",
                text=model.text or "",
                service_url=model.service_url or "",
                channel_id=model.channel_id or "",
            ),
            conversation_type=model.conversation_type or "",
        )


@dataclass(frozen=True, slots=True)
class UpdateStream:
    handle: StreamHandle
    delta: str

    @classmethod
    def from_model(cls, model: teamsapi.UpdateStreamInput) -> UpdateStream:
        return cls(handle=StreamHandle.from_model(model.handle), delta=model.delta or "")


@dataclass(frozen=True, slots=True)
class FinishStream:
    handle: StreamHandle

    @classmethod
    def from_model(cls, model: teamsapi.FinishStreamInput) -> FinishStream:
        return cls(handle=StreamHandle.from_model(model.handle))


def post_message_metadata(model: teamsapi.PostMessageInput) -> TextMetadata:
    return TextMetadata(
        sender_id="",
        conversation_id=model.conversation_id,
        thread_id=model.thread_id or "",
        text=model.text,
        service_url=model.service_url or "",
        channel_id=model.channel_id or "",
    )


@dataclass(frozen=True, slots=True)
class ApprovalPrompt:
    metadata: TextMetadata
    tool_id: str
    tool_name: str
    tool_input: str
    session_id: str
    """Opaque to the Outbound Connector: returned as `s` in the card's Action.Submit data."""

    @classmethod
    def from_model(cls, model: teamsapi.PostApprovalPromptInput) -> ApprovalPrompt:
        return cls(
            metadata=TextMetadata(
                sender_id="",
                conversation_id=model.conversation_id,
                thread_id=model.thread_id or "",
                text="",
                service_url=model.service_url or "",
                channel_id=model.channel_id or "",
            ),
            tool_id=model.tool_id,
            tool_name=model.tool_name,
            tool_input=model.tool_input or "",
            session_id=model.session_id or "",
        )


@dataclass(frozen=True, slots=True)
class UpdateMessage:
    metadata: TextMetadata
    message_id: str

    @classmethod
    def from_model(cls, model: teamsapi.UpdateMessageInput) -> UpdateMessage:
        return cls(
            metadata=TextMetadata(
                sender_id="",
                conversation_id=model.conversation_id,
                thread_id="",
                text=model.text,
                service_url=model.service_url or "",
                channel_id=model.channel_id or "",
            ),
            message_id=model.message_id,
        )
