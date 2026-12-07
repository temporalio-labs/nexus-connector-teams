# Setup

## Requirements

- Python 3.11 or later and [uv](https://docs.astral.sh/uv/). The lock file is pinned to Python 3.14.
- [temporalio](https://github.com/temporalio/sdk-python) 1.35.0 (installed; requires ≥ 1.35.0).
- [microsoft-teams-apps](https://github.com/microsoft/teams-ai) 2.2.1 (installed; requires ≥ 2.2.1, < 3).
- Temporal Server 1.32 or later, or Temporal Cloud. For a local dev server, Temporal CLI 1.9.1 or later.
  The Outbound Connector's namespace needs **standalone activities with completion callbacks**
  (see [Start Temporal](#start-temporal)).

## Azure Bot and Entra App Registration

The Outbound Connector drives one Teams bot. Before running it you need:

1. A **Microsoft Entra app registration** in your tenant. Note its application (client) ID and directory
   (tenant) ID.
2. A **client secret** under Certificates & Secrets in that registration.
3. An **Azure Bot** resource pointing at that Entra app, with the Microsoft Teams channel enabled and the bot
   installed in the conversations it will post to.

The Outbound Connector only sends messages; it does not receive them. Inbound messages and card-button clicks
go to the bot's messaging webhook, which this connector does not serve.

## Environment Variables

Set these for the Outbound Connector (`uv run nexus-connector-teams`). The [setup page](#setup-page)
shows the same list and tests your values. The tables below are generated from
`src/nexus_connector_teams/config.py` with `make docs`: change a variable there, not here.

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

<!-- settings:end -->

The Temporal section lists every variable the Temporal SDK's envconfig reads, except `TEMPORAL_CODEC_*`,
which the Python SDK reads and ignores. The `TEMPORAL_*` variables and the `temporal` CLI's profile file
(`temporal.toml`) are read the same way the CLI reads them. A variable overrides the file.

The Teams SDK reads `CLOUD` and `OAUTH_URL` from the environment itself unless it is handed them; the Outbound
Connector hands it these settings' values (and the credentials and service URL), so what it uses is what the
table says. It never uses the SDK's `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID`, `SERVICE_URL` or `PORT`, nor
`MANAGED_IDENTITY_CLIENT_ID` (the client secret takes precedence) or
`DANGEROUSLY_ALLOW_UNAUTHENTICATED_REQUESTS` (the Outbound Connector serves no incoming HTTP).

The Network variables are read by libraries straight from the process's environment, not by the
Outbound Connector: set them where it runs. Each says which library reads it.

The namespace defaults to `connectors`. To use another, set `TEMPORAL_NAMESPACE` or the profile's
`namespace`. `default` is an ordinary name: `TEMPORAL_NAMESPACE=default` uses the `default` namespace.

All Nexus connectors default to the same `connectors` namespace, and their task queues keep them apart. This
connector's task queue is `nexus-connector-teams`; set `NEXUS_TASK_QUEUE` to change it. Two copies serving
different bots in one namespace need different task queues. Each process's private stream queue
(`<queue>-stream-<hex>`) is named after its task queue and is unique per process, so sharing the namespace
doesn't affect it.

Do not put `MICROSOFT_APP_PASSWORD` in your shell history. Use:

```bash
read -rs MICROSOFT_APP_PASSWORD && export MICROSOFT_APP_PASSWORD
```

## Setup page

To work out the variables in a form and test them before starting the Outbound Connector, run:

```bash
make configui    # or: uv run python -m nexus_connector_teams.configui --addr localhost:8090
```

and open <http://localhost:8090>. The page shows every variable above with its help and default, and
the value set in the terminal you started it from. Secrets (`MICROSOFT_APP_PASSWORD`, `TEMPORAL_API_KEY`,
`TEMPORAL_TLS_CLIENT_KEY_DATA`, `TEMPORAL_GRPC_META_*`) show only as set or not set; a secret you type is
used for the test only, never shown again or saved. A value from the Temporal profile file shows as a note
under its variable. The Network variables are read-only: the page shows them as the libraries read them
where you started it, with a proxy's password as `****`, and the Test runs with them; to change one, set it
in your shell and start the page again. **Test** checks:

- **Settings**: every variable, as the Outbound Connector checks them at startup, listing every problem at once.
- **Temporal**: it says which profile file and profile it read, connects as the Outbound Connector would, then checks that the namespace exists and that a
  Nexus endpoint targets it and the task queue (`NEXUS_TASK_QUEUE`). If none does, it shows the
  command to create one. If it can't list endpoints (as on Temporal Cloud without permission), it
  warns instead.
- **Outbound Connector**: it builds the Teams SDK's App from the values as the Outbound Connector does and gets a Bot
  Framework token through it (App, TokenManager, MSAL), from the `CLOUD`'s Microsoft Entra
  (`login.microsoftonline.com` for `Public`), through any proxy set. A wrong tenant, app ID or password,
  or an expired secret, shows as a problem naming the variable to fix, with Entra's `AADSTS` code. It doesn't check the Azure Bot resource or where the bot is installed, and it posts
  nothing to Teams.

The page ends with the `export` lines to set, with a `<set NAME>` placeholder for each secret. It never
changes the Outbound Connector's environment, it only answers on localhost, and the Outbound Connector never
imports it.

## Start Temporal

For a local dev server, start it with the Outbound Connector's namespace and the dynamic config flag it
requires:

```bash
temporal server start-dev \
  --dynamic-config-value activity.enableCallbacks=true \
  --namespace connectors \
  --namespace teams-test
```

`connectors` is the Outbound Connector's default namespace. `teams-test` stands in for a caller namespace
during development. The local dev server does not persist state across restarts — the endpoint must be
recreated each time (see [Create the Nexus Endpoint](#create-the-nexus-endpoint)).

On Temporal Cloud, confirm with Temporal that standalone activities with completion callbacks are enabled for
the Outbound Connector's namespace before running.

## Create the Nexus Endpoint

After the server is running, create the endpoint that callers use to reach the Outbound Connector:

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

If any required `MICROSOFT_*` variables are missing or the Temporal connection fails, startup exits
with a single report listing every problem at once. Credentials are not validated at startup; a wrong
app ID, password, or tenant appears on the first Teams call. To check them first, use the
[setup page](#setup-page).

You can run as many Outbound Connector processes as you like on the same task queue. Each gets its own private
stream task queue; see [Stream Pinning](troubleshooting.md#stream-pinning) for why this matters.

## Connecting to Temporal Cloud

Set connection variables alongside the Microsoft ones:

```bash
export TEMPORAL_ADDRESS=<your-namespace>.tmprl.cloud:7233
export TEMPORAL_NAMESPACE=<your-namespace>
export TEMPORAL_API_KEY=<your-api-key>
```

Or configure them in a `temporal` CLI profile and set `TEMPORAL_PROFILE=<profile>`. The Outbound Connector
reads connection settings with the same envconfig the `temporal` CLI uses.
