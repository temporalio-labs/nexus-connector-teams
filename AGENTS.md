# AGENTS.md

Instructions for AI agents that set up, run, call, and change this connector. README.md has the
overview; the docs/ directory has full explanations; this file has what you need to act, and the
mistakes to avoid.

## What this is

A Temporal connector for **one Microsoft Teams bot** (Python, Microsoft Teams SDK
`microsoft-teams-apps`). One program, the Outbound Connector (`nexus-connector-teams`), serves the
`TeamsService` Nexus service behind a Nexus endpoint. Workflows in any namespace call it; they need
no Microsoft credentials or Teams SDK of their own. Each operation starts one **standalone
activity** with `TemporalNexusClient.start_activity`, and the server completes the operation through
the activity's completion callback.

| Operation | What it does |
|---|---|
| `beginStream` | Opens a native Teams stream in a **1:1** conversation; returns a `StreamHandle` `{id, conversationId, transportMode, taskQueue}`. |
| `updateStream` | Appends Markdown `delta` to the stream. Takes the handle. |
| `finishStream` | Closes the stream. Takes the handle. |
| `postMessage` | Posts Markdown `text`, or replies to `threadId`. |
| `postApprovalPrompt` | Posts an Adaptive Card with Approve / Deny for a tool call (`toolId`, `toolName`, `toolInput`, opaque `sessionId`). |
| `updateMessage` | Replaces the text of the bot's message `messageId`. |

It was moved out of the agent harness (`temporal-agent-harness/nexus/ui_connector/teams_activity_worker`),
which called the same activities directly from Go.

## Requirements

- Python 3.11+ and uv. `temporalio` 1.35+ (for `nexus.temporal_operation` and
  `TemporalNexusClient.start_activity`).
- Temporal Server 1.32+ (Temporal CLI 1.9.1+ for a dev server), or Temporal Cloud. The
  Outbound Connector's namespace needs **standalone activities with completion callbacks**: dev server
  `--dynamic-config-value activity.enableCallbacks=true`. On Temporal Cloud, ask the user to
  confirm with Temporal that it is enabled. Don't assume.
- An Azure Bot with the Teams channel, backed by an Entra app: `MICROSOFT_APP_ID` (client ID),
  `MICROSOFT_APP_PASSWORD` (client secret), `MICROSOFT_TENANT_ID`. Optional `TEAMS_SERVICE_URL`
  (default `https://smba.trafficmanager.net/teams/`), `CLOUD` (`Public`, `USGov`, `USGovDoD`,
  `China`) and `OAUTH_URL`. The Teams SDK reads `CLOUD` and `OAUTH_URL` from the environment itself
  unless handed them; `teams.new_platform` always hands it the settings' values.
- Proxies and CA bundles (`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, `NO_PROXY` and their lower-case
  forms, `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`/`CURL_CA_BUNDLE`) are read by
  libraries (httpx2, requests, the Temporal core) from the process's environment. They are listed in
  the Network section as external, read-only variables: set them where the process runs. Python's
  urllib reads the lower-case proxy name first.
- **Never print, log, or echo the app password**, and don't put it on a command line. `Settings`
  keeps it out of its repr; keep it out of any new log line.
- Temporal connection: the SDK's envconfig, like the `temporal` CLI (`TEMPORAL_ADDRESS`,
  `TEMPORAL_NAMESPACE`, `TEMPORAL_API_KEY`, `TEMPORAL_TLS_*`, `TEMPORAL_PROFILE`, the profile
  file). Defaults `localhost:7233`, namespace `connectors`.
- `connectors` is used only when neither `TEMPORAL_NAMESPACE` nor the profile sets a namespace;
  `TEMPORAL_NAMESPACE=default` uses `default`, so don't special-case that name. All Nexus
  connectors default to `connectors` and are kept apart by task queue (`NEXUS_TASK_QUEUE`). Two
  copies serving different bots in one namespace need different task queues.

## Run it

1. Start Temporal:

   ```bash
   temporal server start-dev --dynamic-config-value activity.enableCallbacks=true \
     --namespace connectors --namespace teams-test
   ```

2. Create the endpoint (the dev server forgets it on restart; create it again):

   ```bash
   temporal operator nexus endpoint create --name teams-endpoint \
     --target-namespace connectors --target-task-queue nexus-connector-teams \
     --description-file ./endpoint-description.md
   ```

3. Set `MICROSOFT_APP_ID`, `MICROSOFT_TENANT_ID`, `MICROSOFT_APP_PASSWORD` (ask the user to set the
   password themselves), optionally `NEXUS_TASK_QUEUE` (default `nexus-connector-teams`), then
   `uv run nexus-connector-teams`.

   To work out and test the variables with the user, run `make configui` and have them open
   http://localhost:8090 (localhost only; they type the password there, not you). Its Test checks
   every variable as startup does, connects to Temporal, checks the namespace and that an endpoint
   targets it and the task queue, and gets a Bot Framework token through the same App, TokenManager
   and MSAL path the Outbound Connector uses (`teams.new_platform`), naming the variable to fix for
   a wrong tenant, app ID or password (AADSTS90002/900023, 700016, 7000215, 7000222). It shows the
   Network variables read-only, as the process it runs in has them (a proxy's password masked), and
   refuses them in a Test. It changes no environment and posts nothing to Teams; it lists the
   `export` lines. The full list of variables is in docs/setup.md, generated from
   `src/nexus_connector_teams/config.py`.

## Call it

Generate typed callers with nexgen 0.2.9 from `teams.nexusrpc.yaml`: `make clients` writes Go,
Python, TypeScript, and Java into `.build/clients/<language>`. See [docs/clients.md](docs/clients.md)
for the generated packages and the per-language nexgen commands, and [docs/usage.md](docs/usage.md)
for a Go workflow that streams then posts and the Python example.
`tests/caller.py` is a working Python caller for every operation. JSON fields are camelCase.

## Rules that break things when ignored

- **Pass the stream handle back unchanged.** Its `taskQueue` is the private queue of the process
  holding the Teams SDK stream in memory. `updateStream`/`finishStream` run there with a 10s
  schedule-to-start timeout. Never start them on the shared queue: no worker there runs them.
- **Streams die with their process.** After a restart, the old handle's queue has no poller and
  the call times out in 10s. Fall back to `postMessage`.
- **Streaming is 1:1 only.** `beginStream` with `conversationType` `channel` or `groupChat` fails
  with `InvalidTeamsActivityInput`. Use `postMessage` there.
- **Every operation makes one attempt** (start-to-close 5m, maximum attempts 1), matching the
  harness. Don't add retries without an idempotency story: a retried post posts twice.
- **Activity IDs are `teams-<operation>-<Nexus request ID>`** (conflict `USE_EXISTING`, reuse
  `REJECT_DUPLICATE`), so a retried Nexus start reaches the same activity. Keep them derived from
  the request ID.
- **`sessionId` on `postApprovalPrompt` is opaque.** It goes into the card's `Action.Submit` data
  as `s` for the bot's webhook (the harness sends `teams:<conversationId>`). Don't parse it.
- **One process per pair of workers.** `new_workers` makes the shared-queue worker and the
  private stream worker; both must run in the process that owns the `TeamsPlatform`.

## Check it is working

- At startup the Outbound Connector logs `Serving TeamsService for app <id> (tenant <id>) in
  namespace ... on task queue ...; streams this process opens run on '<queue>-stream-<hex>'`. If
  configuration or the Temporal connection fails, it exits with a single report listing every
  problem: missing `MICROSOFT_*` variables, any Temporal client config error, and any connection
  failure.
- Each operation logs `Teams operation completed` or `Teams operation failed` (`LOG_LEVEL`,
  `LOG_FORMAT`; docs/troubleshooting.md#logs).
- The credentials aren't checked at startup: the first call shows a bad app ID, password, or
  tenant as an error from the Teams SDK. The setup page's Test (`make configui`) checks them first.
- In the Web UI, the Outbound Connector's namespace (`connectors` by default) shows one standalone
  activity per operation under Activities.
- A caller workflow that never progresses usually means no worker polls the caller's own task
  queue, or the endpoint targets the wrong namespace or task queue.

## Errors

| Type | Cause | Fix |
|---|---|---|
| `HandlerError` `BAD_REQUEST` / `PayloadValidationError` | Input outside the contract (missing required field, unknown field, wrong type). Details list each `path` and `reason`. | Fix the input. |
| `InvalidTeamsActivityInput` (non-retryable) | Blank `postMessage` text; streaming in a channel or group chat. | Fix the request, or post instead of streaming. |
| `ValueError` "not active on this worker" | Stream already finished, or handle altered. | Begin a new stream, or post. |
| Schedule-to-start timeout | The process holding the stream stopped. | Post the rest with `postMessage`. |
| Teams SDK errors | Credentials, permissions, Bot Framework HTTP errors. | Check the bot's setup and that it is installed in the conversation. |

## Changing the code

### Commands

```bash
uv sync
make test          # all tests; e2e tests start a dev server via start_local (temporal CLI on PATH, else downloaded)
make test-unit     # pytest -m "not e2e"
make lint          # ruff check, ruff format --check, pyright
make generate      # regenerate src/nexus_connector_teams/generated/teamsapi (downloads nexgen 0.2.9 to .build/)
make clients       # go/python/typescript/java callers into .build/clients/
make docs          # regenerate docs/setup.md's table of environment variables from config.py
make configui      # serve the setup page on http://localhost:8090
make ci            # lint + test
```

Tests never contact Microsoft and need no credentials (`tests/fakes.py`). Never run anything
against a real Teams tenant without the user's go-ahead: it posts messages.

### Rules for changes

- The contract is `teams.nexusrpc.yaml`. After editing it, run `make generate` and commit
  `generated/teamsapi`; never edit generated code by hand. CI fails if it is stale. Optional
  fields are `None` in Python; `contracts.py` turns them into `""` for the platform.
- `platform.py` holds the Teams SDK calls and is the harness's code with only the contract-boundary
  changes; keep Temporal imports out of it. It raises `ContractError` for requests that can't be
  done; `activities.py` maps that to `InvalidTeamsActivityInput`.
- A new operation needs: the contract, `make generate`, an activity in `activities.py`
  registered in `new_workers` on the right queue, a `@nexus.temporal_operation` in `service.py`,
  and a case in `tests/caller.py` and `tests/test_e2e.py`.
- **A new environment variable goes in `config.py` only**: a `Variable` with its help, default,
  `required` and parse function, in a section of `PROGRAM`, read in `Settings.from_env` (and the
  startup log line if it matters there; never the password). Then run `make docs`;
  `tests/test_docs.py` fails while docs/setup.md is stale. Never read the environment directly
  (`os.environ`, `os.getenv`, `os.putenv`, ...): only `settings/env.py` may, and
  `tests/test_settings_nobypass.py` fails otherwise. Code takes an `Env` (`os_env()` in `main`, a
  dict in tests and on the setup page).
- A variable a library reads from the process's environment itself, which the code can't hand an
  `Env` to, is listed with `external=` (what reads it), `aliases=` and, if part of it is secret,
  `mask=`, and gets no parse function. If the Teams SDK can take a value as an argument instead, add
  an ordinary variable and pass it in `teams.new_platform`, as `CLOUD` and `OAUTH_URL` are.
- **Build Teams SDK objects only in `teams.new_platform`.** The Outbound Connector and the setup
  page's check both call it, so the Test reaches Microsoft as the Outbound Connector does.
  `configui/` and `worker.py` must not make an HTTP client, MSAL application, `App` or `ApiClient`
  themselves; `tests/test_configui_ownclient.py` fails otherwise.
- The setup page must never send a secret's value: `/api/settings` gives only whether it is set
  (an external variable's value masked), and every Test message goes through `redact_all` with
  `redactions`. The Outbound Connector must never import `configui`.
- For a test that guards a fix, break the fix and confirm the test fails before calling it done.
  Checked this way: the stream queue pin (both e2e stream tests), schedule-to-start, retry policy,
  request-ID activity IDs, the `InvalidTeamsActivityInput` mapping, and the card's `s` value.

### How the code works

- `service.py`: `TeamsServiceHandler(activities)`, one `@nexus.temporal_operation` per operation,
  each `client.start_activity(self.activities.<op>, input, id=activity_id(op, ctx), ...)` with
  `START_TO_CLOSE_TIMEOUT` (5m) and `RETRY_POLICY` (1 attempt). `update_stream`/`finish_stream`
  add `task_queue=input.handle.task_queue` and `PINNED_SCHEDULE_TO_START_TIMEOUT` (10s).
- `activities.py`: `TeamsActivities(platform)`; activity names `BeginStream`, `UpdateStream`,
  `FinishStream`, `PostMessage`, `PostApprovalPrompt`, `UpdateMessage`.
- `contracts.py`: frozen dataclasses (`TextMetadata`, `StreamHandle`, `BeginStream`, ...) built
  from the generated models with `from_model`.
- `platform.py`: `TeamsPlatform` keeps open streams in `self.streams` by stream ID; `begin_stream`
  waits up to 30s for the first chunk's activity ID; `approval_card` builds the card.
- `config.py`: `PROGRAM` (every variable, in sections), `Settings.from_env(env)` (loads through
  `PROGRAM.load`, which reports every problem at once), `temporal_connect_config(env)` (envconfig
  from the same env + defaults).
- `settings/`: `Program`, `Section`, `Variable` (with `external`, `aliases`, `mask`), `Family`, `Env`
  (`os_env()` or a dict), `Temporal` (the Temporal section: every variable Python's envconfig reads),
  `mask_url_password`, `external_value`, `markdown` for the docs table. A port of the Go connectors'
  `settings` package; `Variable.aliases_first` (urllib's proxy order) is Python's only addition.
- `teams.py`: `new_platform(settings, worker_task_queue) -> TeamsPlatform` builds the App (cloud,
  credentials, service URL, `ApiClientSettings(oauth_url=...)`, no unauthenticated requests) and an
  `api_factory` sharing its HTTP client and token; `bot_token(platform)` resolves the token an
  ApiClient sends.
- `worker.py`: `stream_task_queue`, `new_workers`, `main` (reads `os_env()` once, builds the
  platform with `new_platform`).
- `logs.py`: `configure(level, format)` (`LOG_LEVEL`, `LOG_FORMAT`), `TextFormatter`, `JsonFormatter`.
  `activities.py`'s `_operation` logs one line per operation with `activity.logger`: ids and
  outcome only, never message text.
- `configui/`: the setup page, never imported by the Outbound Connector. `server.py` (`/api/settings`,
  `/api/test`, the same JSON as the Go connectors' configui) and `temporal.py` are generic;
  `index.html` is the Go connectors' file, unchanged; `connector.py` has `programs()` and the Entra
  token check (`get_token`: `new_platform` + `bot_token` in a thread; `token_problem` maps the
  AADSTS code from the TokenManager's logged error_description, or from MSAL's authority-discovery
  error for an unknown tenant). `/api/settings` adds the Go page's `external` and
  `temporalProfile` (`temporal.describe_profile`, loaded with temporalio's `ClientConfig.load`).
  A Test runs against a dict built from the process's environment with the page's values in place
  of every variable `PROGRAM` owns except the external ones. `gendocs.py` writes docs/setup.md's table.
- `tests/`: `fakes.py` (fake API client, conversations, and stream; `fake_teams()` builds a
  platform), `caller.py` (caller workflows, kept apart so the sandbox never imports the Teams SDK),
  unit tests per module, `test_settings_nobypass.py`, `test_docs.py`, `test_configui.py` (the real
  Teams SDK and MSAL, with `msal.authority.tenant_discovery` and
  `ConfidentialClientApplication.acquire_token_for_client` faked; its Temporal test is e2e),
  `test_configui_ownclient.py`, `test_teams.py`, and `test_e2e.py`.
