# Testing

## Commands

```bash
uv sync            # install dependencies
make test          # all tests, including end-to-end
make test-unit     # unit tests only (skips e2e: pytest -m "not e2e")
make lint          # ruff check, ruff format --check, pyright
make fmt           # ruff check --fix, ruff format
make docs          # regenerate docs/setup.md's table of environment variables from config.py
make generate      # regenerate src/nexus_connector_teams/generated/teamsapi from teams.nexusrpc.yaml
make clients       # generate callers for Go, Python, TypeScript, Java into .build/clients/
make ci            # lint + test, as CI runs them
```

## Test Suites

The tests never contact Microsoft and require no credentials. `tests/fakes.py` provides a fake Teams SDK API
client and stream that the unit and e2e tests use in place of the real SDK; `tests/test_configui.py` runs the
real Teams SDK and MSAL with MSAL's two network steps (authority discovery and the token request) faked.

| File | What it tests |
|---|---|
| `tests/test_activities.py` | Each activity's input translation and Teams platform calls. |
| `tests/test_cards.py` | Approval card structure and button data. |
| `tests/test_config.py` | `Settings.from_env` and `temporal_connect_config` from an environment. |
| `tests/test_settings.py` | The settings package: `Program.load` (every problem at once), families, the docs table. |
| `tests/test_settings_nobypass.py` | No source file outside `settings/env.py` reads the environment directly (`os.environ`, `os.getenv`, ...). |
| `tests/test_docs.py` | `docs/setup.md`'s table matches `config.PROGRAM`; run `make docs` when it fails. |
| `tests/test_configui.py` | The setup page: the settings JSON (secrets only as set or not, the Go page's keys), external variables (read-only, masked, refused if posted), the Temporal profile, the Host and JSON checks, bad test requests, the Settings check matching startup, the Entra token check through the Teams SDK with each `AADSTS` code mapped and the page's `CLOUD` used, secrets never returned, the Outbound Connector not importing it, and (e2e) the Temporal check against a dev server. |
| `tests/test_configui_ownclient.py` | Neither `configui/` nor `worker.py` makes an HTTP client, MSAL application or Teams SDK `App`/`ApiClient` of its own: they come from `teams.new_platform`. |
| `tests/test_teams.py` | `teams.new_platform` takes the cloud, OAuth URL, credentials and service URL from the settings, never from the variables the Teams SDK reads itself. |
| `tests/test_contracts.py` | Contract dataclass construction and validation. |
| `tests/test_platform.py` | `TeamsPlatform`: stream lifecycle, message posting, card posting. |
| `tests/test_worker.py` | Outbound Connector startup and task queue configuration. |
| `tests/test_e2e.py` | End-to-end: a caller workflow calls the Outbound Connector through a real Nexus endpoint. |
| `tests/test_emulator.py` | Optional: every operation through a real Nexus endpoint, with the real Teams SDK, against the Microsoft 365 Agents Playground. See [Emulator Test](#emulator-test). |
| `tests/test_configui_gendocs.py` | The setup page's `gendocs` writer: updates the table between the markers, and fails on a missing file or missing markers. |
| `tests/test_configui_temporal.py` | The setup page's Temporal profile helpers: the profile summary, the default config file path per platform, and each profile setting as its variable. |

## End-to-End Tests

The e2e tests start a real Temporal dev server with `WorkflowEnvironment.start_local`. They use the
`temporal` CLI on the `PATH` when one is present, or download a compatible version automatically. They create
two namespaces:

- `connectors` — the Outbound Connector's namespace.
- `teams-test` — a caller namespace.

A caller workflow calls `TeamsService` through a Nexus endpoint. The tests verify:

- Every operation starts its activity with the right options (task queue, ID, timeouts, retry policy).
- With two Outbound Connector processes on one task queue, every stream is updated and finished by the process
  that opened it (stream pinning).
- A request the Outbound Connector can't do fails with `InvalidTeamsActivityInput` without calling Teams.
- Input outside the contract fails with `BAD_REQUEST` / `PayloadValidationError` without starting an activity.

## Emulator Test

`tests/test_emulator.py` runs every operation against the
[Microsoft 365 Agents Playground](https://www.npmjs.com/package/@microsoft/m365agentsplayground), a local
Teams emulator, with the real Teams SDK instead of the fakes. It needs Node.js (`npx`) and no Microsoft
account. It is skipped unless you ask for it, because it downloads the Playground from npm:

```bash
TEAMS_EMULATOR=1 uv run pytest tests/test_emulator.py -v
```

The Playground answers a message with a card with `202` and no message ID, where Teams returns `201` with
the ID, so `postApprovalPrompt` fails there with "Teams activity response missing id". The test expects
that failure. The Playground has no delete and no way to read the conversation back, so check how
messages look by eye in its UI.

## No Real-Teams Test Workflow

There is no test workflow that contacts a real Microsoft Teams tenant. Running against a real bot would post
messages and requires Microsoft credentials. Never run anything against a real Teams tenant without the
user's explicit go-ahead.

## Verifying a Fix

Before calling a fix done, revert it and confirm the guarding test fails with the expected message. A test
that passes with the fix reverted is not evidence. The following have been verified this way:

- Stream queue pinning (both e2e stream tests).
- Schedule-to-start timeout.
- Retry policy (maximum attempts 1).
- Activity IDs from the Nexus request ID.
- `InvalidTeamsActivityInput` mapping.
- Approval card `s` value.
