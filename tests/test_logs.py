import json
import logging

import pytest
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from fakes import FakeTeams, fake_teams
from nexus_connector_teams import logs
from nexus_connector_teams.activities import TeamsActivities
from nexus_connector_teams.config import Settings
from nexus_connector_teams.generated import teamsapi

CREDENTIALS = {"MICROSOFT_TENANT_ID": "tenant", "MICROSOFT_APP_ID": "app", "MICROSOFT_APP_PASSWORD": "pass-SECRET-1"}
MESSAGE_TEXT = "MESSAGE-CONTENT-must-not-be-logged"


def test_log_level_and_format_default_to_info_and_text() -> None:
    settings = Settings.from_env(CREDENTIALS)

    assert (settings.log_level, settings.log_format) == (logging.INFO, "text")


@pytest.mark.parametrize(
    ("value", "level"),
    [("debug", logging.DEBUG), ("info", logging.INFO), ("warn", logging.WARNING), ("error", logging.ERROR)],
)
def test_log_level_takes_the_temporal_cli_values(value: str, level: int) -> None:
    assert Settings.from_env({**CREDENTIALS, "LOG_LEVEL": value}).log_level == level


def test_log_format_json() -> None:
    assert Settings.from_env({**CREDENTIALS, "LOG_FORMAT": "json"}).log_format == "json"


def test_invalid_log_settings_are_reported_with_the_other_problems() -> None:
    with pytest.raises(ValueError) as error:
        Settings.from_env({"LOG_LEVEL": "warning", "LOG_FORMAT": "xml"})

    message = str(error.value)
    assert "LOG_LEVEL must be debug, info, warn, error; got 'warning'" in message
    assert "LOG_FORMAT must be text, json; got 'xml'" in message
    assert "MICROSOFT_TENANT_ID is required" in message


def _record(**extra: object) -> logging.LogRecord:
    record = logging.LogRecord("some.logger", logging.WARNING, __file__, 1, "hello %s", ("world",), None)
    record.__dict__.update(extra)
    return record


def test_json_format_has_time_level_logger_message_and_extra_fields() -> None:
    line = json.loads(logs.JsonFormatter().format(_record(operation="postMessage", nested={"a": 1})))

    assert list(line) == ["time", "level", "logger", "msg", "operation", "nested"]
    assert (line["level"], line["logger"], line["msg"]) == ("WARN", "some.logger", "hello world")
    assert (line["operation"], line["nested"]) == ("postMessage", {"a": 1})


def test_text_format_is_key_value_pairs() -> None:
    line = logs.TextFormatter().format(_record(operation="postMessage", nested={"a": 1}, error="x: y"))

    assert line.startswith("time=")
    assert line.endswith(
        ' level=WARN logger=some.logger msg="hello world" operation=postMessage nested.a=1 error="x: y"'
    )


def test_configure_replaces_its_own_handler_and_sets_the_level() -> None:
    root = logging.getLogger()
    saved = (root.handlers[:], root.level)
    try:
        logs.configure(logging.DEBUG, "text")
        logs.configure(logging.ERROR, "json")

        ours = [h for h in root.handlers if isinstance(h.formatter, logs.JsonFormatter | logs.TextFormatter)]
        assert [type(h.formatter) for h in ours] == [logs.JsonFormatter]
        assert root.level == logging.ERROR
    finally:
        root.handlers, root.level = saved


@pytest.fixture
def teams() -> FakeTeams:
    return fake_teams()


def _operation_lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage().startswith("Teams operation")]


def _assert_no_secret_or_content(record: logging.LogRecord) -> None:
    for formatter in (logs.TextFormatter(), logs.JsonFormatter()):
        line = formatter.format(record)
        assert MESSAGE_TEXT not in line
        assert CREDENTIALS["MICROSOFT_APP_PASSWORD"] not in line


async def test_each_operation_logs_one_info_line_with_its_outcome(
    teams: FakeTeams, caplog: pytest.LogCaptureFixture
) -> None:
    activities = TeamsActivities(teams.platform)

    with caplog.at_level(logging.INFO):
        await ActivityEnvironment().run(
            activities.post_message, teamsapi.PostMessageInput(conversation_id="conversation-1", text=MESSAGE_TEXT)
        )

    [record] = _operation_lines(caplog)
    assert record.levelno == logging.INFO
    assert record.getMessage() == "Teams operation completed"
    fields = vars(record)
    assert (fields["operation"], fields["conversation_id"], fields["outcome"]) == (
        "postMessage",
        "conversation-1",
        "completed",
    )
    assert "activity_id" in fields["temporal_activity"]
    _assert_no_secret_or_content(record)


async def test_a_failed_operation_logs_the_error(
    teams: FakeTeams, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    activities = TeamsActivities(teams.platform)

    async def forbidden(*_: object) -> None:
        raise RuntimeError("403 Forbidden")

    monkeypatch.setattr(teams.platform, "_create_or_reply", forbidden)

    with caplog.at_level(logging.INFO), pytest.raises(RuntimeError):
        await ActivityEnvironment().run(
            activities.post_message, teamsapi.PostMessageInput(conversation_id="conversation-1", text=MESSAGE_TEXT)
        )

    [record] = _operation_lines(caplog)
    assert record.levelno == logging.INFO
    fields = vars(record)
    assert (fields["operation"], fields["conversation_id"], fields["outcome"], fields["error"]) == (
        "postMessage",
        "conversation-1",
        "failed",
        "RuntimeError: 403 Forbidden",
    )
    _assert_no_secret_or_content(record)


async def test_a_refused_operation_logs_the_mapped_error(teams: FakeTeams, caplog: pytest.LogCaptureFixture) -> None:
    activities = TeamsActivities(teams.platform)

    with caplog.at_level(logging.INFO), pytest.raises(ApplicationError):
        await ActivityEnvironment().run(
            activities.begin_stream,
            teamsapi.BeginStreamInput(conversation_id="channel-1", conversation_type="channel"),
        )

    [record] = _operation_lines(caplog)
    assert (vars(record)["operation"], vars(record)["outcome"]) == ("beginStream", "failed")
    assert vars(record)["error"].startswith("ApplicationError: ")
