# How It Works

## Architecture

```
 namespace: your caller                         namespace: connectors
┌──────────────────────────┐  Nexus     ┌──────────────────────────────────────────┐        ┌───────┐
│ your workflow            │──────────▶ │ TeamsService (shared queue)              │──────▶ │ Teams │
│  beginStream → handle    │  endpoint  │  each operation → one standalone activity│  Bot   └───────┘
│  updateStream(handle)    │ ◀───────── │  updateStream/finishStream → the private │ Framework
│  finishStream(handle)    │ completion │  queue of the process holding the stream │
└──────────────────────────┘  callback  └──────────────────────────────────────────┘
```

## Code Structure

| File | Contents |
|---|---|
| `teams.nexusrpc.yaml` | The contract: operations, inputs, outputs, and validation rules. |
| `src/nexus_connector_teams/generated/teamsapi/` | Python types and service definition generated from the contract by nexgen. Never edit by hand. |
| `src/nexus_connector_teams/service.py` | `TeamsServiceHandler`: one `@nexus.temporal_operation` per operation, each starting one standalone activity with `TemporalNexusClient.start_activity`. |
| `src/nexus_connector_teams/activities.py` | `TeamsActivities`: one activity per operation (`BeginStream`, `UpdateStream`, `FinishStream`, `PostMessage`, `PostApprovalPrompt`, `UpdateMessage`). Translates generated inputs to platform types and maps `ContractError` to `InvalidTeamsActivityInput`. |
| `src/nexus_connector_teams/contracts.py` | Frozen dataclasses built from the generated models with `from_model`, and `ContractError`. |
| `src/nexus_connector_teams/platform.py` | `TeamsPlatform`: Teams SDK calls, the approval card, and in-memory stream management. No Temporal imports. |
| `src/nexus_connector_teams/config.py` | Every environment variable the Outbound Connector reads (`PROGRAM`), with its help, default and check; `Settings.from_env(env)`, which loads them through `PROGRAM`; and the Temporal connection (`temporal_connect_config(env)`). |
| `src/nexus_connector_teams/settings/` | Declaring and reading environment variables: `Program`, `Section`, `Variable`, `Family`, and `Env` (`os_env()` or a dict). `env.py` is the only code that reads the process's environment; a test fails if any other does. `docs.py` generates the table in `docs/setup.md`. |
| `src/nexus_connector_teams/teams.py` | `new_platform(settings, worker_task_queue)`: the one place the Teams SDK's `App` and `ApiClient`s are built, handing the SDK every value it would otherwise read from the environment (`CLOUD`, `OAUTH_URL`, the credentials). The Outbound Connector and the setup page both use it; `bot_token(platform)` gets a token the way each Bot Framework call does. |
| `src/nexus_connector_teams/worker.py` | `stream_task_queue`, `new_workers`, and `main`, which loads `Settings` and the Temporal connection from `os_env()` and builds the platform with `new_platform`. |
| `src/nexus_connector_teams/configui/` | The setup page (`make configui`): shows `config.PROGRAM`, tests values without changing any environment, and lists the `export` lines. `server.py` and `temporal.py` are generic, `index.html` is the same file as in the Go connectors, and `connector.py` has this connector's Entra token check, through `teams.new_platform` and `teams.bot_token`. Not part of the Outbound Connector, which never imports it. `gendocs.py` writes `docs/setup.md`'s table (`make docs`). |
| `endpoint-description.md` | The endpoint description shown to callers in the Temporal UI. |

## Operation Lifecycle

1. The caller's workflow schedules a Nexus operation on the endpoint.
2. The server routes it to the shared task queue in `connectors`.
3. The generated types decode and validate the input.
4. `TeamsServiceHandler` starts a standalone activity with:
   - ID `teams-<operation>-<Nexus request ID>`
   - Conflict policy `USE_EXISTING`, reuse policy `REJECT_DUPLICATE`
   - Start-to-close timeout: 5 minutes; maximum attempts: 1
   - For `updateStream`/`finishStream`: the task queue from the stream handle's `taskQueue` field,
     with a 10-second schedule-to-start timeout
5. The activity runs in an Outbound Connector process, calls the Teams SDK, and returns.
6. The server completes the caller's Nexus operation through the activity's completion callback.

A retried Nexus start reaches the same activity (same ID), so it does not call Teams again.

## Worker Processes

Each Outbound Connector process runs two workers via `new_workers`:

- **Shared-queue worker**: polls `nexus-connector-teams` (or `NEXUS_TASK_QUEUE`). Runs the Nexus service and
  the activities for `beginStream`, `postMessage`, `postApprovalPrompt`, and `updateMessage`.
- **Private stream worker**: polls `<shared queue>-stream-<random hex>`, unique per process. Runs the
  activities for `updateStream` and `finishStream` for streams this process opened.

Both workers share the same `TeamsPlatform` instance, which holds the open streams in memory. See
[Stream Pinning](troubleshooting.md#stream-pinning).

## Regenerating the Contract Bindings

After editing `teams.nexusrpc.yaml`, regenerate the Python bindings and commit them:

```bash
make generate
```

CI fails if the generated code is out of date. Never edit files in
`src/nexus_connector_teams/generated/teamsapi/` by hand.

## Adding an Operation

A new operation requires changes in five places:

1. Add it to `teams.nexusrpc.yaml` and run `make generate`.
2. Add an activity to `activities.py` and register it in `new_workers` on the right queue.
3. Add a `@nexus.temporal_operation` to `service.py`.
4. Add a caller workflow to `tests/caller.py`.
5. Add a test case to `tests/test_e2e.py`.

A new environment variable goes in `config.py` only: a `Variable` with its help, default and parse
function, in a section of `PROGRAM`, read in `Settings.from_env`. Then run `make docs` to regenerate the
[environment-variable table](setup.md#environment-variables); a test fails while it is stale. Never read
the environment directly. Never log the app password.
