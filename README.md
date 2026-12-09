![Nexus Connectors](docs/images/NexusConnectors.webp)

# Microsoft Teams Connector

A Nexus connector lets a Temporal workflow work with a system outside Temporal without writing that
integration itself. It runs as a Temporal worker and offers its operations through a
[Nexus](https://docs.temporal.io/nexus) endpoint, so it is written once and called from any language
Temporal supports. The connector holds the credentials, and you decide which namespaces may call
which endpoint.

The Microsoft Teams connector runs as one program, the Outbound Connector, which serves Nexus
operations that post and stream messages as your bot in Teams conversations: it sends messages
**out** of Temporal to Teams. Your workflow needs no Microsoft credentials or Teams SDK of its own.

```
 your namespace                         namespace: connectors
┌──────────────────────┐    Nexus     ┌──────────────────────────────────────┐
│ your workflow        │────────────▶ │ Outbound Connector:                  │
│  postMessage(input)  │   endpoint   │  TeamsService.<operation> →          │
│  (or stream ops)     │ ◀─────────── │  posts as the bot in Teams           │
└──────────────────────┘              └──────────────────────────────────────┘
```

| Operation | What it does in Teams |
|---|---|
| `beginStream` | Opens a streamed reply in a one-to-one chat. Returns a handle. |
| `updateStream` | Adds Markdown to the streamed reply. |
| `finishStream` | Closes the streamed reply. |
| `postMessage` | Posts Markdown text, or replies to a thread. |
| `postApprovalPrompt` | Posts a card with Approve and Deny buttons. |
| `updateMessage` | Replaces the text of a message the bot posted. |

The contract, [`teams.nexusrpc.yaml`](teams.nexusrpc.yaml), describes every field.

## When to use it

**Use the Outbound Connector** when workflows post messages, stream replies, or ask a person to
approve a step in Microsoft Teams. For a single workflow, an activity that calls Teams is often
enough. Behind a Nexus endpoint, the Outbound Connector adds what an activity in your own worker
can't: other teams, namespaces and languages post through the same Outbound Connector, the
Microsoft app credentials live only on it, and access is granted per endpoint. Each call adds a
Nexus hop.

What to know before you start:

- **It only sends.** Messages users send and card clicks go to your bot's own messaging webhook,
  not to this connector. The `sessionId` you pass to `postApprovalPrompt` comes back with the
  click, so pass whatever your webhook needs to route it; see [Errors](docs/errors.md) for the
  button data.
- **Streaming works only in one-to-one chats.** In a channel or group chat, use `postMessage`.
- **A streamed reply lives in the Outbound Connector process that opened it.** If that process
  restarts, finish the reply with `postMessage`.
- **Nothing is retried.** Each operation makes one attempt, unlike the other connectors. See
  [Known Gaps](docs/troubleshooting.md#known-gaps).

It is not a fit when:

- You need retries after a Teams 429 or 5xx built in.
- You need the posted message's ID back from `postMessage` or `postApprovalPrompt`: they return
  nothing today.
- You need payloads encrypted with your codec: this connector doesn't support it yet.

## Documentation

There are a lot of options, because the connector is meant to be flexible enough for different
Teams setups. Most of them can stay at their defaults: you need a handful of settings to get
started.

**Setup**

- [Setup](docs/setup.md): register the bot in Azure and Microsoft Entra, create the endpoint, set
  the environment variables and run the Outbound Connector.
- There is a setup page that tests your configuration and makes sure everything is set up right:
  run `make configui` and open <http://localhost:8090>.
- At startup, the Outbound Connector checks all its settings, and won't start if anything is wrong;
  it tells you what to fix.

**How to call it**

- [Usage](docs/usage.md): calling each operation from Go and Python.
- [Typed clients](docs/clients.md): generating typed callers from the contract for Go, Python,
  TypeScript and Java.

**Usage**

- [Errors](docs/errors.md): error types, the retry policy, and the approval card's button data.
- [Troubleshooting](docs/troubleshooting.md): common problems, streamed replies, and known gaps.

**Testing**

- [Testing](docs/testing.md): the test suites, which need no Microsoft account. A good place to get
  sample code: a working caller that calls every operation. An optional test runs every operation
  against a local Teams emulator: `TEAMS_EMULATOR=1 uv run pytest tests/test_emulator.py`.

**For maintainers**

- [How it works](docs/how-it-works.md): the design and the code.

AI agents: see [AGENTS.md](AGENTS.md).

## License

MIT License, please see [LICENSE](LICENSE) for details.
