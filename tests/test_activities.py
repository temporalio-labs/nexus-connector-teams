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
