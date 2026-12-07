"""Builds the Teams SDK objects the Outbound Connector uses from its Settings. The Outbound Connector
builds its platform here and the setup page's Test builds one here too, so the Test gets its
Microsoft Entra token the way the Outbound Connector's Bot Framework calls do: App, TokenManager, MSAL.

Every value the Teams SDK would otherwise read from the process's environment is handed to it:
the credentials and service URL (CLIENT_ID, CLIENT_SECRET, TENANT_ID and SERVICE_URL are then never
used), the cloud (CLOUD), the OAuth URL (OAUTH_URL) and whether to accept unauthenticated requests
(DANGEROUSLY_ALLOW_UNAUTHENTICATED_REQUESTS, which only matters to an incoming HTTP server; the
Outbound Connector never starts one). So the page's values reach the Test, and the settings list is the whole
story. MANAGED_IDENTITY_CLIENT_ID is still read, but with a client secret the SDK never uses it;
PORT is read only by `App.start`, which the Outbound Connector doesn't call.
"""

from __future__ import annotations

from microsoft_teams.api import ApiClient
from microsoft_teams.api.clients.api_client_settings import ApiClientSettings
from microsoft_teams.apps import App
from microsoft_teams.common.http.client_token import resolve_token

from .config import Settings
from .platform import TeamsPlatform


def new_platform(settings: Settings, worker_task_queue: str) -> TeamsPlatform:
    """The Outbound Connector's Teams platform for settings: its App (whose TokenManager gets tokens from
    Microsoft Entra through MSAL), and an ApiClient for each service URL, sharing the App's HTTP
    client and token. Builds nothing that starts serving or sends a request."""
    api_settings = ApiClientSettings(oauth_url=settings.oauth_url or settings.cloud.token_service_url)
    app = App(
        client_id=settings.microsoft_app_id,
        client_secret=settings.microsoft_app_password,
        tenant_id=settings.microsoft_tenant_id,
        service_url=settings.teams_service_url,
        cloud=settings.cloud,
        api_client_settings=api_settings,
        dangerously_allow_unauthenticated_requests=False,
    )

    def api_factory(service_url: str) -> ApiClient:
        return ApiClient(service_url, app.api.http, api_settings, cloud=app.cloud)

    return TeamsPlatform(
        app_id=settings.microsoft_app_id,
        default_service_url=settings.teams_service_url,
        api_factory=api_factory,
        worker_task_queue=worker_task_queue,
        app=app,
    )


async def bot_token(platform: TeamsPlatform) -> str | None:
    """A Bot Framework token, got as each of the platform's Bot Framework calls gets the token for
    its Authorization header: from the ApiClient's token, which asks the App's TokenManager, which
    asks MSAL. Raises what they raise."""
    return await resolve_token(platform.api_factory(platform.default_service_url).http.token)
