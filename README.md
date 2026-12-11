<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/NexusConnectorsLogo2Dark.png">
  <img alt="Nexus Connectors" src="docs/images/NexusConnectorsLogo2.png">
</picture>
</p>

# Microsoft Teams Connector

> [!WARNING]
> This project is experimental and may change without notice.
>
> - It may never become a long-term supported Temporal product. It may change drastically, or stop
>   being maintained.
> - There is no extra charge for the connector itself. On Temporal Cloud, the Actions it uses are
>   billed at the standard rate.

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

The contract, [`teams.nexusrpc.yaml`](clients/teams.nexusrpc.yaml), describes every field.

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
- **Not yet supported:** getting the posted message's ID back from `postMessage` or
  `postApprovalPrompt`, and encrypting payloads with your codec.

## Documentation

**How it works**

- [How it works](docs/how-it-works.md): the architecture, guarantees and stream pinning.

**Setup**

There are a lot of options, because the connector is meant to be flexible enough for different
Teams setups. Most of them can stay at their defaults: you need a handful of settings to get
started.

- [Setup](docs/setup.md): register the bot in Azure and Microsoft Entra, create the endpoint, set
  the environment variables and run the Outbound Connector.
- There is a setup page that tests your configuration and makes sure everything is set up right:
  run `make configui` and open <http://localhost:8090>.
- At startup, the Outbound Connector checks all its settings, and won't start if anything is wrong;
  it tells you what to fix.

**How to call it**

- [Usage](docs/usage.md): calling each operation from Go and Python.
- [Typed clients](clients/README.md): generated callers for Go, Python, TypeScript, Java and C#.

**Usage**

- [Errors](docs/errors.md): error types, the retry policy, and the approval card's button data.
- [Troubleshooting](docs/troubleshooting.md): common problems and known gaps.

**Testing**

- [Testing](docs/testing.md): running the tests, which need no Microsoft account, and a local Teams
  emulator. The test caller is working sample code for every operation.

AI agents: see [AGENTS.md](AGENTS.md).

## License

MIT License, please see [LICENSE](LICENSE) for details.
