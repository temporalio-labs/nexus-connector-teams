# Setup

## Requirements

- Python 3.11 or later and [uv](https://docs.astral.sh/uv/).
- Temporal Server 1.32 or later, or Temporal Cloud. For a local dev server, Temporal CLI 1.9.1 or later.
  The Outbound Connector's namespace needs **standalone activities with completion callbacks**
  (see [Start Temporal](#start-temporal)).

## Azure Bot and Entra App Registration

The Outbound Connector drives one Teams bot. To set one up (Microsoft's version:
[Teams SDK manual configuration](https://learn.microsoft.com/en-us/microsoftteams/platform/teams-sdk/teams/configuration/manual-configuration)):

1. In the [Microsoft Entra admin center](https://entra.microsoft.com), **App registrations > New
   registration**, single tenant. Note its **Application (client) ID** (`MICROSOFT_APP_ID`) and
   **Directory (tenant) ID** (`MICROSOFT_TENANT_ID`).
2. In the registration, **Certificates & secrets > Client secrets > New client secret**. Copy its
   **Value** (`MICROSOFT_APP_PASSWORD`).
3. In the [Azure portal](https://portal.azure.com), **Create a resource > Azure Bot**: type **Single
   Tenant**, creation type **Use existing app registration**, with the app ID and tenant ID.
4. In the bot, **Settings > Channels**: add **Microsoft Teams**. Leave **Settings > Configuration >
   Messaging endpoint** empty unless you run a webhook for replies (see below).
5. In the [Teams Developer Portal](https://dev.teams.microsoft.com/apps), **New app**, then **App
   features > Bot > Enter a bot ID** with the app ID, and the scopes it will post in (Personal, Team,
   Group chat). **Publish > Download the app package**.
6. In Teams, **Apps > Manage your apps > Upload an app > Upload a custom app** with the package, and add
   it to the team or chat it will post to. If the option is missing, your Teams admin must allow
   custom apps.

## Environment Variables

Set these for the Outbound Connector (`uv run nexus-connector-teams`). The [setup page](#setup-page)
shows the same list and tests your values. Only the three `MICROSOFT_*` variables are required.

<!-- settings:start -->
### Microsoft Entra app and bot

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `MICROSOFT_TENANT_ID` | yes |  | The Entra tenant (directory) ID: the app registration's Directory (tenant) ID. |
| `MICROSOFT_APP_ID` | yes |  | The Entra app's application (client) ID, also the bot's ID. |
| `MICROSOFT_APP_PASSWORD` (secret) | yes |  | A client secret of the Entra app (its value, not its secret ID), from Certificates & secrets. Never logged. Keep it out of your shell history: `read -rs MICROSOFT_APP_PASSWORD && export MICROSOFT_APP_PASSWORD`. |
| `CLOUD` |  | Public | The Microsoft cloud the bot is in: `Public`, `USGov`, `USGovDoD`, `China`, in any case (`USGov` is GCC High). It sets the Microsoft Entra login endpoint, the Bot Framework token scope and the default `OAUTH_URL`. The Outbound Connector hands it to the Teams SDK, which would otherwise read `CLOUD` from the environment itself, so the setup page's Test uses the page's value. `TEAMS_SERVICE_URL`'s default is the public cloud's. |
| `TEAMS_SERVICE_URL` |  | https://smba.trafficmanager.net/teams/ | The Bot Framework service URL, for a call that has no `serviceUrl`. |
| `OAUTH_URL` |  | the cloud's Bot Framework token service | The Bot Framework token service for user sign-in (OAuth), such as `https://europe.token.botframework.com` for a regional bot. The Teams SDK uses it only for user-token and sign-in calls, which the Outbound Connector doesn't make. The Outbound Connector hands it to the Teams SDK, which would otherwise read `OAUTH_URL` from the environment itself. |

### Nexus

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `NEXUS_TASK_QUEUE` |  | nexus-connector-teams | The shared task queue the Nexus endpoint targets. Two copies serving different bots in one namespace need different task queues. Each process also polls its own private stream queue, `<queue>-stream-<hex>`. |

### Temporal

gRPC headers sent with every call to Temporal: `TEMPORAL_GRPC_META_<NAME>` sends header `<name>`, lower case with `-` for `_`. Shown as secrets, since a header can hold credentials.

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `TEMPORAL_ADDRESS` |  | localhost:7233 | The Temporal frontend's `host:port`; for Temporal Cloud, the namespace's gRPC endpoint. The Temporal SDK's `envconfig` reads this and every variable below as the `temporal` CLI does: each one that is set overrides the profile file's value. See [Connecting to Temporal Cloud](#connecting-to-temporal-cloud). |
| `TEMPORAL_NAMESPACE` |  | connectors | The namespace the Outbound Connector runs in. The Nexus endpoint must target it and the task queue `NEXUS_TASK_QUEUE`. Unset or empty, and with no namespace in the profile, it is `connectors`, which all connectors share, kept apart by task queue. `default` is an ordinary name. |
| `TEMPORAL_API_KEY` (secret) |  | none | An API key, for a Temporal Cloud namespace that uses API key authentication. Turns on TLS unless `TEMPORAL_TLS` is `false`. |
| `TEMPORAL_PROFILE` |  | default | The profile to read from the profile file. If it is set and the file has no such profile, the program can't connect; `default` may be missing. |
| `TEMPORAL_CONFIG_FILE` |  | temporalio/temporal.toml in the user's config directory | The profile file, which `temporal config set` writes. A missing file is fine: only the variables apply. The user's config directory is `~/.config` on Linux (or `$XDG_CONFIG_HOME`), `~/Library/Application Support` on macOS and `%APPDATA%` on Windows. |
| `TEMPORAL_TLS` |  | on with an API key or any TLS setting, else off | `true` or `1` to connect with TLS, `false` or `0` not to. Any other value is ignored. |
| `TEMPORAL_TLS_CLIENT_CERT_PATH` |  | none | The path to the client certificate for mTLS, with `TEMPORAL_TLS_CLIENT_KEY_PATH`. |
| `TEMPORAL_TLS_CLIENT_CERT_DATA` |  | none | The client certificate for mTLS itself, in PEM, instead of a path, with `TEMPORAL_TLS_CLIENT_KEY_DATA`. |
| `TEMPORAL_TLS_CLIENT_KEY_PATH` |  | none | The path to the client certificate's private key, with `TEMPORAL_TLS_CLIENT_CERT_PATH`. |
| `TEMPORAL_TLS_CLIENT_KEY_DATA` (secret) |  | none | The client certificate's private key itself, in PEM, instead of a path, with `TEMPORAL_TLS_CLIENT_CERT_DATA`. |
| `TEMPORAL_TLS_SERVER_CA_CERT_PATH` |  | the system's | The path to the CA certificate to verify the server with, for a server whose certificate the system doesn't trust. |
| `TEMPORAL_TLS_SERVER_CA_CERT_DATA` |  | the system's | The CA certificate itself, in PEM, instead of a path. |
| `TEMPORAL_TLS_SERVER_NAME` |  | the address's host | The name to expect on the server's certificate, and to send as SNI. |
| `TEMPORAL_TLS_DISABLE_HOST_VERIFICATION` |  | false | Has no effect in the Python SDK: `envconfig` reads it, but the Python client doesn't take it, so the server's certificate must still name the host. Like any `TEMPORAL_TLS_*` variable, setting it turns on TLS. |
| `TEMPORAL_GRPC_META_<NAME>` (secret) |  |  | The header's value. |

### Network

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `HTTPS_PROXY` |  | none | *Read by the Teams SDK (httpx2) and MSAL (requests) from the process's environment; first as `https_proxy`, which wins when set, even empty.* The proxy for requests to `https` URLs: the Teams SDK's Bot Framework calls and MSAL's Microsoft Entra token requests. Such as `http://proxy.example:8080`, or `http://user:password@proxy.example:8080` for a proxy that asks for a password. Both read it through Python's `urllib.request.getproxies`, which reads the lower-case name first: when that is set, even empty, the upper-case one is ignored. With no proxy variable set, on macOS and Windows they use the system's proxy settings. The connection to Temporal never uses a proxy. |
| `HTTP_PROXY` |  | none | *Read by the Teams SDK (httpx2) and MSAL (requests) from the process's environment; first as `http_proxy`, which wins when set, even empty.* The proxy for requests to `http` URLs, in the same form as `HTTPS_PROXY`. The Outbound Connector's requests use `https` unless `TEAMS_SERVICE_URL` or a call's `serviceUrl` is an `http` URL. Both read it through Python's `urllib.request.getproxies`, which reads the lower-case name first: when that is set, even empty, the upper-case one is ignored. With no proxy variable set, on macOS and Windows they use the system's proxy settings. The connection to Temporal never uses a proxy. |
| `ALL_PROXY` |  | none | *Read by the Teams SDK (httpx2) and MSAL (requests) from the process's environment; first as `all_proxy`, which wins when set, even empty.* The proxy for requests whose scheme's own variable isn't set, in the same form as `HTTPS_PROXY`. Both read it through Python's `urllib.request.getproxies`, which reads the lower-case name first: when that is set, even empty, the upper-case one is ignored. With no proxy variable set, on macOS and Windows they use the system's proxy settings. The connection to Temporal never uses a proxy. |
| `NO_PROXY` |  | none | *Read by the Teams SDK (httpx2) and MSAL (requests) from the process's environment; first as `no_proxy`, which wins when set, even empty.* Hosts reached without a proxy: a comma-separated list of host names or domains (each with its subdomains) and IP addresses, or `*` for every host. Both read it through Python's `urllib.request.getproxies`, which reads the lower-case name first: when that is set, even empty, the upper-case one is ignored. With no proxy variable set, on macOS and Windows they use the system's proxy settings. The connection to Temporal never uses a proxy. |
| `SSL_CERT_FILE` |  | the system's | *Read by the Teams SDK (httpx2) and the Temporal SDK's core (rustls-native-certs) from the process's environment.* A PEM file of the CA certificates to trust instead of the system's, for the Teams SDK's Bot Framework calls (httpx2, which then ignores `SSL_CERT_DIR`) and for a TLS connection to Temporal without `TEMPORAL_TLS_SERVER_CA_CERT_*`. MSAL's Entra token requests don't use it: see `REQUESTS_CA_BUNDLE`. |
| `SSL_CERT_DIR` |  | the system's | *Read by the Teams SDK (httpx2) and the Temporal SDK's core (rustls-native-certs) from the process's environment.* A directory of CA certificates (with OpenSSL's hashed names) to trust instead of the system's, for the same connections as `SSL_CERT_FILE`: httpx2 reads it only when `SSL_CERT_FILE` is unset; the Temporal SDK reads both, and takes a `:`-separated list of directories. MSAL's Entra token requests don't use it. |
| `REQUESTS_CA_BUNDLE` |  | the certifi package's bundle | *Read by MSAL (requests) from the process's environment; also as `CURL_CA_BUNDLE` when unset or empty.* A PEM file of the CA certificates to trust for MSAL's Microsoft Entra token requests, instead of the certifi package's bundle, which requests uses rather than the system's. The Teams SDK's Bot Framework calls and the connection to Temporal don't use it: see `SSL_CERT_FILE`. |

### Logging

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `LOG_LEVEL` |  | info | The least severe log lines written: `debug`, `info`, `warn` or `error`. At `info`, one line per operation with its outcome. |
| `LOG_FORMAT` |  | text | `text` (`key=value` pairs) or `json` (one object per line), to stderr. |

<!-- settings:end -->

The Outbound Connector ignores the Teams SDK's own `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID`,
`SERVICE_URL`, `PORT` and `MANAGED_IDENTITY_CLIENT_ID`: use the variables above. It ignores
`TEMPORAL_CODEC_*` too.

## Setup page

To work out the variables in a form and test them before starting the Outbound Connector, run:

```bash
make configui    # or: uv run python -m nexus_connector_teams.configui --addr localhost:8090
```

and open <http://localhost:8090>. The page shows every variable above with the value set in the terminal
you started it from. Secrets show only as set or not set; a secret you type is used for the test only and
never saved. The Network variables are read-only: to change one, set it in your shell and start the page
again. **Test** checks:

- **Settings**: every variable, as the Outbound Connector checks them at startup.
- **Temporal**: it connects as the Outbound Connector would, checks that the namespace exists and that a
  Nexus endpoint targets it and the task queue, and if none does, shows the command to create one.
- **Outbound Connector**: it gets a Bot Framework token from Microsoft Entra as the Outbound Connector
  does. A wrong tenant, app ID or password, or an expired secret, shows as a problem naming the variable
  to fix. It doesn't check the Azure Bot resource or where the bot is installed, and posts nothing to Teams.

The page ends with the `export` lines to set. It only answers on localhost and never changes the
Outbound Connector's environment.

## Start Temporal

For a local dev server, start it with the Outbound Connector's namespace and the dynamic config flag it
requires:

```bash
temporal server start-dev \
  --dynamic-config-value activity.enableCallbacks=true \
  --namespace connectors \
  --namespace teams-test
```

`connectors` is the Outbound Connector's default namespace; `teams-test` stands in for a caller
namespace. The dev server forgets the endpoint when it restarts, so create it again each time.

On Temporal Cloud, confirm with Temporal that standalone activities with completion callbacks are enabled for
the Outbound Connector's namespace before running.

## Create the Nexus Endpoint

Create the endpoint that callers use to reach the Outbound Connector:

```bash
temporal operator nexus endpoint create \
  --name teams-endpoint \
  --target-namespace connectors \
  --target-task-queue nexus-connector-teams \
  --description-file ./endpoint-description.md
```

On Temporal Cloud, create it in the Cloud UI or with `tcld`, and allow only the caller namespaces that
should post as the bot.

## Run the Outbound Connector

```bash
export MICROSOFT_APP_ID=... MICROSOFT_TENANT_ID=...
read -rs MICROSOFT_APP_PASSWORD && export MICROSOFT_APP_PASSWORD
uv run nexus-connector-teams
```

On startup it logs:

```
Serving TeamsService for app <id> (tenant <id>) in namespace 'connectors' at <address>,
on task queue 'nexus-connector-teams'; streams this process opens run on 'nexus-connector-teams-stream-<hex>'
```

If anything is wrong, it exits with a report listing every problem. Credentials aren't checked at
startup: a wrong one shows up on the first Teams call, so check them first with the
[setup page](#setup-page).

You can run as many Outbound Connector processes as you like on the same task queue; see
[Stream Pinning](how-it-works.md#stream-pinning).

## Connecting to Temporal Cloud

Set connection variables alongside the Microsoft ones:

```bash
export TEMPORAL_ADDRESS=<your-namespace>.tmprl.cloud:7233
export TEMPORAL_NAMESPACE=<your-namespace>
export TEMPORAL_API_KEY=<your-api-key>
```

Or configure them in a `temporal` CLI profile and set `TEMPORAL_PROFILE=<profile>`.

## Send a Test Message

With the Outbound Connector running and the bot added to a team, copy a channel's link (**... > Get link
to channel**); its conversation ID is the URL-decoded `19:...@thread.tacv2` part. Then, in another
terminal (same `TEMPORAL_*` variables; caller namespace `teams-test`, endpoint `teams-endpoint`):

```bash
uv run python tests/send_message.py '19:...@thread.tacv2' 'Hello from Temporal'
```

The message appears in the channel, and the Outbound Connector logs `Teams operation completed`. A 1:1
chat's ID comes only from the bot's webhook. If it fails, see [Troubleshooting](troubleshooting.md).
