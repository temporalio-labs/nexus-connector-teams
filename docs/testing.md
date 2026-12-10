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

The tests never contact Microsoft and need no credentials: they use a fake Teams SDK client
(`tests/fakes.py`).

## End-to-End Tests

The e2e tests start a real Temporal dev server with the `temporal` CLI on the `PATH`, or download one.
A caller workflow in namespace `teams-test` calls every operation through a real Nexus endpoint to the
Outbound Connector in `connectors`. [`tests/caller.py`](../tests/caller.py) has those caller workflows,
and is good sample code.

## Emulator Test

`tests/test_emulator.py` runs every operation with the real Teams SDK against the
[Microsoft 365 Agents Playground](https://www.npmjs.com/package/@microsoft/m365agentsplayground), a local
Teams emulator. It needs Node.js (`npx`) and no Microsoft account, and is skipped unless you ask for it,
because it downloads the Playground from npm:

```bash
TEAMS_EMULATOR=1 uv run pytest tests/test_emulator.py -v
```

`postApprovalPrompt` is expected to fail there with "Teams activity response missing id": the Playground
returns no message ID for a card. The Playground can't read the conversation back, so check how messages
look in its UI.

## Against Real Teams

No test contacts a real Teams tenant, because it would post messages. To try one by hand you need a
test tenant, the [Entra app's credentials](setup.md#azure-bot-and-entra-app-registration) and a
conversation the bot is installed in; then [send a test message](setup.md#send-a-test-message).
