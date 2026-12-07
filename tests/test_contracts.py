from typing import Any

import pytest
import temporalio.converter
from temporalio.exceptions import ApplicationError

from nexus_connector_teams.contracts import (
    ApprovalPrompt,
    BeginStream,
    FinishStream,
    StreamHandle,
    UpdateMessage,
    UpdateStream,
    post_message_metadata,
)
from nexus_connector_teams.generated import teamsapi

CONVERTER = temporalio.converter.DataConverter.default.payload_converter


def decode(value: dict[str, Any], type_hint: type) -> Any:
    """Decode JSON as a payload from a caller in any language would be, with the default converter."""
    payload = temporalio.converter.JSONPlainPayloadConverter().to_payload(value)
    assert payload is not None
    return CONVERTER.from_payloads([payload], [type_hint])[0]


def encode(value: object) -> Any:
    payload = CONVERTER.to_payloads([value])[0]
    return temporalio.converter.JSONPlainPayloadConverter().from_payload(payload)


HANDLE = {
    "id": "stream-1",
    "conversationId": "conversation-1",
    "transportMode": "native",
    "taskQueue": "teams-worker-1",
}


def test_begin_stream_parses_camel_case_json_field_names() -> None:
    request = BeginStream.from_model(
        decode(
            {
                "senderId": "user-1",
                "conversationId": "conversation-1",
                "threadId": "message-1",
                "text": "hello",
                "serviceUrl": "https://example.test/teams/",
                "channelId": "msteams",
                "conversationType": "personal",
            },
            teamsapi.BeginStreamInput,
        )
    )

    assert request.metadata.conversation_id == "conversation-1"
    assert request.metadata.sender_id == "user-1"
    assert request.metadata.thread_id == "message-1"
    assert request.metadata.text == "hello"
    assert request.metadata.service_url == "https://example.test/teams/"
    assert request.metadata.channel_id == "msteams"
    assert request.conversation_type == "personal"


def test_begin_stream_fills_left_out_fields_with_empty_strings() -> None:
    request = BeginStream.from_model(decode({"conversationId": "conversation-1"}, teamsapi.BeginStreamInput))

    assert request.conversation_type == ""
    assert request.metadata.text == ""
    assert request.metadata.service_url == ""
    assert request.metadata.channel_id == ""


def test_stream_handle_round_trips_with_the_default_data_converter() -> None:
    handle = decode(HANDLE, teamsapi.StreamHandle)

    assert encode(handle) == HANDLE
    assert StreamHandle.from_model(handle).to_model() == handle


def test_update_and_finish_stream_take_the_handle_back_unchanged() -> None:
    update = UpdateStream.from_model(decode({"handle": HANDLE, "delta": "hello"}, teamsapi.UpdateStreamInput))
    finish = FinishStream.from_model(decode({"handle": HANDLE}, teamsapi.FinishStreamInput))

    assert update.delta == "hello"
    assert update.handle == finish.handle
    assert finish.handle.id == "stream-1"
    assert finish.handle.conversation_id == "conversation-1"
    assert finish.handle.task_queue == "teams-worker-1"


def test_post_message_parses_thread_reply() -> None:
    metadata = post_message_metadata(
        decode({"conversationId": "conversation-1", "threadId": "root-1", "text": "hi"}, teamsapi.PostMessageInput)
    )

    assert (metadata.conversation_id, metadata.thread_id, metadata.text) == ("conversation-1", "root-1", "hi")


def test_approval_prompt_carries_the_opaque_session_id() -> None:
    prompt = ApprovalPrompt.from_model(
        decode(
            {
                "conversationId": "conversation-1",
                "toolId": "tool-1",
                "toolName": "deploy",
                "toolInput": "{}",
                "sessionId": "teams:conversation-1",
            },
            teamsapi.PostApprovalPromptInput,
        )
    )

    assert prompt.session_id == "teams:conversation-1"
    assert prompt.metadata.conversation_id == "conversation-1"
    assert (prompt.tool_id, prompt.tool_name, prompt.tool_input) == ("tool-1", "deploy", "{}")


def test_update_message_parses_message_id() -> None:
    request = UpdateMessage.from_model(
        decode(
            {"conversationId": "conversation-1", "messageId": "card-1", "text": "resolved"},
            teamsapi.UpdateMessageInput,
        )
    )

    assert request.message_id == "card-1"
    assert request.metadata.text == "resolved"


@pytest.mark.parametrize(
    ("value", "type_hint", "path"),
    [
        ({}, teamsapi.BeginStreamInput, "conversationId"),
        ({"conversationId": ""}, teamsapi.BeginStreamInput, "conversationId"),
        ({"conversationId": "c", "sessionId": "teams:c"}, teamsapi.BeginStreamInput, "sessionId"),
        ({"handle": {**HANDLE, "taskQueue": ""}}, teamsapi.FinishStreamInput, "handle.taskQueue"),
        ({"delta": "hi"}, teamsapi.UpdateStreamInput, "handle"),
        ({"conversationId": "c"}, teamsapi.PostMessageInput, "text"),
        ({"conversationId": "c", "toolName": "deploy"}, teamsapi.PostApprovalPromptInput, "toolId"),
        ({"conversationId": "c", "text": "resolved"}, teamsapi.UpdateMessageInput, "messageId"),
    ],
)
def test_contract_refuses_invalid_input_without_retrying(value: dict[str, Any], type_hint: type, path: str) -> None:
    with pytest.raises(ApplicationError) as error:
        decode(value, type_hint)

    assert error.value.type == "PayloadValidationError"
    assert error.value.non_retryable
    assert path in {violation.path for violation in error.value.details[0]}
