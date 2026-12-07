"""teams.new_platform hands the Teams SDK every value it would otherwise read from the process's
environment, so the settings, not the SDK's own reads, are the source."""

from __future__ import annotations

import pytest
from microsoft_teams.api.auth.cloud_environment import US_GOV

from nexus_connector_teams.config import Settings
from nexus_connector_teams.teams import new_platform

CREDENTIALS = {"MICROSOFT_TENANT_ID": "tenant", "MICROSOFT_APP_ID": "app", "MICROSOFT_APP_PASSWORD": "secret"}


@pytest.fixture(autouse=True)
def sdk_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the Teams SDK would read, all different from the settings."""
    for name, value in {
        "CLOUD": "China",
        "OAUTH_URL": "https://env.example",
        "CLIENT_ID": "env-app",
        "CLIENT_SECRET": "env-secret",
        "TENANT_ID": "env-tenant",
        "SERVICE_URL": "https://env.example/teams",
        "DANGEROUSLY_ALLOW_UNAUTHENTICATED_REQUESTS": "not a boolean",  # the SDK raises reading it
    }.items():
        monkeypatch.setenv(name, value)


def test_new_platform_takes_every_value_from_the_settings() -> None:
    settings = Settings.from_env(
        {
            **CREDENTIALS,
            "CLOUD": "USGov",
            "OAUTH_URL": "https://europe.token.botframework.com/",
            "TEAMS_SERVICE_URL": "https://smba.example/teams/",
        }
    )
    platform = new_platform(settings, "queue-stream-1")
    app = platform.app
    assert app is not None
    assert app.cloud is US_GOV
    assert app.credentials is not None
    assert (app.credentials.client_id, app.credentials.tenant_id) == ("app", "tenant")
    assert app.api.service_url == "https://smba.example/teams"
    assert app.options.dangerously_allow_unauthenticated_requests is False
    api = platform.api_factory("https://smba.other.example/teams")
    for client in [app.api, api]:
        assert client._api_client_settings.oauth_url == "https://europe.token.botframework.com"
    assert api.http is app.api.http, "every ApiClient shares the App's HTTP client and token"
    assert (platform.app_id, platform.default_service_url, platform.worker_task_queue) == (
        "app",
        "https://smba.example/teams/",
        "queue-stream-1",
    )


def test_new_platform_defaults_the_oauth_url_to_the_clouds() -> None:
    platform = new_platform(Settings.from_env({**CREDENTIALS, "CLOUD": "usgov"}), "q")
    assert platform.app is not None
    assert platform.app.api._api_client_settings.oauth_url == US_GOV.token_service_url
    assert platform.api_factory("https://x")._api_client_settings.oauth_url == US_GOV.token_service_url


def test_cloud_and_oauth_url_are_checked() -> None:
    with pytest.raises(ValueError) as e:
        Settings.from_env({**CREDENTIALS, "CLOUD": "Mars", "OAUTH_URL": "europe.token.botframework.com"})
    assert str(e.value).split("\n") == [
        "CLOUD must be one of Public, USGov, USGovDoD, China; got 'Mars'",
        "OAUTH_URL must be an http or https URL, such as https://europe.token.botframework.com; "
        "got 'europe.token.botframework.com'",
    ]
