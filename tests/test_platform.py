import pytest

from fakes import FakeApi, FakeConversations, FakeTeams, fake_teams
from nexus_connector_teams.contracts import (
    ApprovalPrompt,
    BeginStream,
    ContractError,
    FinishStream,
    StreamHandle,
    TextMetadata,
    UpdateMessage,
    UpdateStream,
)
from nexus_connector_teams.platform import (
    STREAM_MODE_NATIVE,
    TeamsPlatform,
)


@pytest.fixture
def teams() -> FakeTeams:
    return fake_teams()


def metadata(*, text: str = "", thread_id: str = "", service_url: str = "https://tenant.test/teams/"):
    return TextMetadata(
        sender_id="user-1",
        conversation_id="conversation-1",
        thread_id=thread_id,
        text=text,
        service_url=service_url,
        channel_id="msteams",
    )


HANDLE = StreamHandle("stream-1", "conversation-1", STREAM_MODE_NATIVE, "teams-worker-1")


async def test_begin_personal_chat_uses_native_streaming(teams: FakeTeams) -> None:
    handle = await teams.platform.begin_stream(BeginStream(metadata=metadata(), conversation_type="personal"))

    assert handle == HANDLE
    [stream] = teams.streams
    assert stream.calls == [("update", "Thinking...")]
    assert stream.reference.conversation.id == "conversation-1"
    assert stream.reference.service_url == "https://tenant.test/teams/"
    assert not teams.conversations.calls
    assert "stream-1" in teams.platform.streams


async def test_begin_stream_sends_the_callers_first_text(teams: FakeTeams) -> None:
    await teams.platform.begin_stream(BeginStream(metadata=metadata(text="Working on it"), conversation_type=""))

    assert teams.streams[0].calls == [("update", "Working on it")]


async def test_begin_personal_chat_propagates_native_stream_failure() -> None:
    conversations = FakeConversations()

    def failed_stream(_api, _reference):
        raise RuntimeError("native stream failed")

    platform = TeamsPlatform(
        app_id="bot-1",
        default_service_url="https://default.test/teams/",
        api_factory=lambda _service_url: FakeApi(conversations),
        worker_task_queue="teams-worker-1",
        stream_factory=failed_stream,
    )

    with pytest.raises(RuntimeError, match="native stream failed"):
        await platform.begin_stream(BeginStream(metadata=metadata(), conversation_type="personal"))

    assert not conversations.calls
    assert not platform.streams


@pytest.mark.parametrize("conversation_type", ["channel", "groupChat"])
async def test_begin_non_personal_chat_rejects_native_streaming(teams: FakeTeams, conversation_type: str) -> None:
    with pytest.raises(ContractError, match="only in personal conversations"):
        await teams.platform.begin_stream(
            BeginStream(metadata=metadata(text="first", thread_id="root-1"), conversation_type=conversation_type)
        )
    assert not teams.conversations.calls
    assert not teams.streams


async def test_native_update_posts_stream_entity(teams: FakeTeams) -> None:
    await teams.platform.begin_stream(BeginStream(metadata=metadata(), conversation_type="personal"))

    await teams.platform.update_stream(UpdateStream(HANDLE, "hello"))

    stream = teams.streams[0]
    assert stream.calls[-1][0] == "emit"
    emitted = stream.calls[-1][1]
    assert emitted.text == "hello"
    assert emitted.text_format == "markdown"


async def test_native_update_skips_empty_delta(teams: FakeTeams) -> None:
    await teams.platform.begin_stream(BeginStream(metadata=metadata(), conversation_type="personal"))

    await teams.platform.update_stream(UpdateStream(HANDLE, ""))

    assert teams.streams[0].calls == [("update", "Thinking...")]


async def test_native_finish_posts_final_stream_message(teams: FakeTeams) -> None:
    await teams.platform.begin_stream(BeginStream(metadata=metadata(), conversation_type="personal"))

    await teams.platform.update_stream(UpdateStream(HANDLE, "complete"))
    await teams.platform.finish_stream(FinishStream(HANDLE))

    stream = teams.streams[0]
    assert stream.calls[-2][0] == "emit"
    assert stream.calls[-2][1].text == "complete"
    assert stream.calls[-1] == ("close",)
    assert "stream-1" not in teams.platform.streams


async def test_post_message_replies_in_thread(teams: FakeTeams) -> None:
    await teams.platform.post_message(metadata(text="hi", thread_id="root-1"))

    call = teams.conversations.calls[0]
    assert call[0:3] == ("reply", "conversation-1", "root-1")
    payload = call[3].model_dump(by_alias=True, exclude_none=True)
    assert payload["text"] == "hi"
    assert payload["textFormat"] == "markdown"
    assert payload["serviceUrl"] == "https://tenant.test/teams/"


async def test_post_message_without_thread_creates_message_on_default_service_url(teams: FakeTeams) -> None:
    await teams.platform.post_message(metadata(text="hi", service_url=""))

    call = teams.conversations.calls[0]
    assert call[0:2] == ("create", "conversation-1")
    assert call[2].model_dump(by_alias=True, exclude_none=True)["serviceUrl"] == "https://default.test/teams/"


async def test_post_message_refuses_blank_text(teams: FakeTeams) -> None:
    with pytest.raises(ContractError, match="text is required"):
        await teams.platform.post_message(metadata(text="  "))
    assert not teams.conversations.calls


async def test_approval_prompt_uses_sdk_adaptive_card(teams: FakeTeams) -> None:
    prompt = ApprovalPrompt(metadata(), "tool-1", "deploy", "{}", "teams:conversation-1")

    await teams.platform.post_approval_prompt(prompt)

    activity = teams.conversations.calls[0][2]
    payload = activity.model_dump(by_alias=True, exclude_none=True)
    card = payload["attachments"][0]["content"]
    assert card["type"] == "AdaptiveCard"
    assert card["actions"][0]["data"]["t"] == "tool-1"
    assert card["actions"][0]["data"]["s"] == "teams:conversation-1"


async def test_update_message_replaces_approval_card(teams: FakeTeams) -> None:
    await teams.platform.update_message(UpdateMessage(metadata(text="resolved"), "card-1"))

    assert teams.conversations.calls[0][0:3] == ("update", "conversation-1", "card-1")
    payload = teams.conversations.calls[0][3].model_dump(by_alias=True, exclude_none=True)
    assert payload["text"] == "resolved"


async def test_update_rejects_stream_owned_by_another_worker(teams: FakeTeams) -> None:
    handle = StreamHandle("missing", "conversation-1", STREAM_MODE_NATIVE, "another-worker")

    with pytest.raises(ValueError, match="not active"):
        await teams.platform.update_stream(UpdateStream(handle, "hello"))


async def test_update_rejects_handle_with_another_transport_mode(teams: FakeTeams) -> None:
    await teams.platform.begin_stream(BeginStream(metadata=metadata(), conversation_type="personal"))
    handle = StreamHandle("stream-1", "conversation-1", "other", "teams-worker-1")

    with pytest.raises(ValueError, match="transport mode"):
        await teams.platform.update_stream(UpdateStream(handle, "hello"))
