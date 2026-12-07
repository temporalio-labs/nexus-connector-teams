from pathlib import Path

import pytest

from nexus_connector_teams.config import (
    DEFAULT_NAMESPACE,
    DEFAULT_SERVICE_URL,
    DEFAULT_TASK_QUEUE,
    Settings,
    temporal_connect_config,
)
from nexus_connector_teams.worker import stream_task_queue

CREDENTIALS = {"MICROSOFT_TENANT_ID": "tenant", "MICROSOFT_APP_ID": "app", "MICROSOFT_APP_PASSWORD": "secret"}


def test_settings_reads_existing_environment_names() -> None:
    settings = Settings.from_env(CREDENTIALS)

    assert settings.microsoft_tenant_id == "tenant"
    assert settings.microsoft_app_id == "app"
    assert settings.microsoft_app_password == "secret"
    assert settings.teams_service_url == DEFAULT_SERVICE_URL
    assert settings.task_queue == DEFAULT_TASK_QUEUE == "nexus-connector-teams"


def test_settings_reads_task_queue_and_service_url() -> None:
    settings = Settings.from_env(
        {**CREDENTIALS, "TEAMS_SERVICE_URL": "https://tenant.test/teams/", "NEXUS_TASK_QUEUE": "teams-other"}
    )

    assert settings.teams_service_url == "https://tenant.test/teams/"
    assert settings.task_queue == "teams-other"


def test_settings_requires_credentials() -> None:
    with pytest.raises(ValueError, match="MICROSOFT_TENANT_ID is required"):
        Settings.from_env({**CREDENTIALS, "MICROSOFT_TENANT_ID": " "})


def test_settings_reports_all_missing_credentials() -> None:
    """All missing required variables are reported in one error, not just the first."""
    with pytest.raises(ValueError) as exc_info:
        Settings.from_env({})

    assert str(exc_info.value) == (
        "MICROSOFT_TENANT_ID is required\nMICROSOFT_APP_ID is required\nMICROSOFT_APP_PASSWORD is required"
    )


def test_settings_blank_optional_values_use_their_defaults() -> None:
    settings = Settings.from_env({**CREDENTIALS, "TEAMS_SERVICE_URL": " ", "NEXUS_TASK_QUEUE": ""})

    assert settings.teams_service_url == DEFAULT_SERVICE_URL
    assert settings.task_queue == DEFAULT_TASK_QUEUE


def test_settings_repr_never_shows_the_app_password() -> None:
    settings = Settings("tenant", "app", "hunter2-secret")

    assert "hunter2-secret" not in repr(settings)
    assert "hunter2-secret" not in str(settings)


# A config file that doesn't exist, so a profile on the machine running the tests can't leak in.
NO_CONFIG_FILE = {"TEMPORAL_CONFIG_FILE": "/nonexistent/temporal.toml"}


def test_temporal_connection_defaults_to_the_connector_namespace() -> None:
    config = temporal_connect_config(NO_CONFIG_FILE)

    assert config.get("namespace") == DEFAULT_NAMESPACE == "connectors"
    assert config.get("target_host") == "localhost:7233"


def test_temporal_connection_reads_the_cli_environment_variables() -> None:
    config = temporal_connect_config(
        {**NO_CONFIG_FILE, "TEMPORAL_ADDRESS": "temporal.test:7233", "TEMPORAL_NAMESPACE": "other"}
    )

    assert config.get("namespace") == "other"
    assert config.get("target_host") == "temporal.test:7233"


def test_temporal_connection_uses_the_connector_namespace_when_the_variable_is_empty() -> None:
    assert temporal_connect_config({**NO_CONFIG_FILE, "TEMPORAL_NAMESPACE": ""}).get("namespace") == DEFAULT_NAMESPACE


def test_temporal_connection_uses_the_default_namespace_when_set_to_it(tmp_path: Path) -> None:
    profile = tmp_path / "temporal.toml"
    profile.write_text('[profile.default]\nnamespace = "default"\n')

    assert temporal_connect_config({**NO_CONFIG_FILE, "TEMPORAL_NAMESPACE": "default"}).get("namespace") == "default"
    assert temporal_connect_config({"TEMPORAL_CONFIG_FILE": str(profile)}).get("namespace") == "default"
    assert (
        temporal_connect_config({"TEMPORAL_CONFIG_FILE": str(profile), "TEMPORAL_NAMESPACE": "mine"}).get("namespace")
        == "mine"
    )


def test_stream_task_queue_is_private_to_the_process() -> None:
    first = stream_task_queue("nexus-connector-teams")

    assert first.startswith("nexus-connector-teams-stream-")
    assert first != stream_task_queue("nexus-connector-teams")
