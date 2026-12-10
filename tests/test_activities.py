import pytest
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from fakes import FakeTeams, fake_teams
from nexus_connector_teams.activities import INVALID_INPUT_ERROR_TYPE, TeamsActivities
from nexus_connector_teams.generated import teamsapi


@pytest.fixture
def teams() -> FakeTeams:
    return fake_teams()


async def test_begin_stream_returns_handle_pinned_to_this_process(teams: FakeTeams) -> None:
    activities = TeamsActivities(teams.platform)

    handle = await ActivityEnvironment().run(
        activities.begin_stream, teamsapi.BeginStreamInput(conversation_id="conversation-1")
    )

    assert handle == teamsapi.StreamHandle(
        id="stream-1", conversation_id="conversation-1", transport_mode="native", task_queue="teams-worker-1"
    )


async def test_begin_stream_in_a_channel_is_refused_without_retrying(teams: FakeTeams) -> None:
    activities = TeamsActivities(teams.platform)

    with pytest.raises(ApplicationError) as error:
        await ActivityEnvironment().run(
            activities.begin_stream,
            teamsapi.BeginStreamInput(conversation_id="conversation-1", conversation_type="channel"),
        )

    assert error.value.type == INVALID_INPUT_ERROR_TYPE == "InvalidTeamsActivityInput"
    assert error.value.non_retryable
    assert "only in personal conversations" in error.value.message


async def test_post_message_with_blank_text_is_refused_without_retrying(teams: FakeTeams) -> None:
    activities = TeamsActivities(teams.platform)

    with pytest.raises(ApplicationError) as error:
        await ActivityEnvironment().run(
            activities.post_message, teamsapi.PostMessageInput(conversation_id="conversation-1", text=" ")
        )

    assert error.value.type == INVALID_INPUT_ERROR_TYPE
    assert error.value.non_retryable
    assert not teams.conversations.calls


async def test_update_of_a_stream_this_process_does_not_hold_is_not_an_input_error(teams: FakeTeams) -> None:
    activities = TeamsActivities(teams.platform)
    handle = teamsapi.StreamHandle(
        id="missing", conversation_id="conversation-1", transport_mode="native", task_queue="teams-worker-1"
    )

    with pytest.raises(ValueError, match="not active on this worker"):
        await ActivityEnvironment().run(
            activities.update_stream, teamsapi.UpdateStreamInput(handle=handle, delta="hello")
        )


# activities.py lines 52-53: finish_stream activity body (not previously tested)
async def test_finish_stream_runs_successfully(teams: FakeTeams) -> None:
    activities = TeamsActivities(teams.platform)
    # Open a stream first so finish_stream has something to close.
    await ActivityEnvironment().run(
        activities.begin_stream, teamsapi.BeginStreamInput(conversation_id="conversation-1")
    )
    handle = teamsapi.StreamHandle(
        id="stream-1", conversation_id="conversation-1", transport_mode="native", task_queue="teams-worker-1"
    )
    await ActivityEnvironment().run(activities.finish_stream, teamsapi.FinishStreamInput(handle=handle))
    assert teams.streams[0].calls[-1] == ("close",)


# activities.py lines 62-63: post_approval_prompt activity body (not previously tested)
async def test_post_approval_prompt_runs_successfully(teams: FakeTeams) -> None:
    activities = TeamsActivities(teams.platform)
    await ActivityEnvironment().run(
        activities.post_approval_prompt,
        teamsapi.PostApprovalPromptInput(
            conversation_id="conversation-1",
            tool_id="tool-1",
            tool_name="deploy",
            session_id="teams:conversation-1",
        ),
    )
    assert len(teams.conversations.calls) == 1
    op, conversation_id, activity = teams.conversations.calls[0]
    assert (op, conversation_id) == ("create", "conversation-1")
    card = activity.model_dump(by_alias=True, exclude_none=True)["attachments"][0]["content"]
    assert [a["data"] for a in card["actions"]] == [
        {"s": "teams:conversation-1", "t": "tool-1", "n": "deploy", "a": True},
        {"s": "teams:conversation-1", "t": "tool-1", "n": "deploy", "a": False},
    ]


# activities.py lines 67-68: update_message activity body (not previously tested)
async def test_update_message_runs_successfully(teams: FakeTeams) -> None:
    activities = TeamsActivities(teams.platform)
    await ActivityEnvironment().run(
        activities.update_message,
        teamsapi.UpdateMessageInput(
            conversation_id="conversation-1",
            message_id="msg-1",
            text="Updated text",
        ),
    )
    assert teams.conversations.calls[0][0] == "update"
    assert teams.conversations.calls[0][2] == "msg-1"
