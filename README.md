![Nexus Connectors](docs/images/NexusConnectors.webp)

# Microsoft Teams Connector

## What are Nexus Connectors?

A Nexus Connector lets a Temporal workflow work with a system outside Temporal, such as a message
broker, a payment provider, a chat platform, or an HTTP API, without writing that integration
itself. Each connector runs as a Temporal worker and offers its operations through a
[Nexus](https://docs.temporal.io/nexus) endpoint. Some operations map directly to one call on the
outside system; others wrap several calls into one durable step, such as creating, finalizing, and
sending an invoice. Because callers reach the connector through Nexus, it is written once and
called from any language Temporal supports, with [typed clients](docs/clients.md) generated from
the connector's contract.

Connectors lower the cost of adopting Temporal. Teams arriving from platforms that ship
hundreds of prebuilt connectors can reach the systems they already depend on without building
each integration by hand, and a service moving into Temporal can keep talking to the services
around it over the Kafka topics or HTTP calls they already use. Running a connector behind a Nexus
endpoint also keeps credentials in one place: the connector holds the keys, and you decide which
namespaces may call which endpoint, such as a read-only endpoint for one team and a read-write one
for another, following the principle of least privilege.

## What is the Microsoft Teams Connector?

**Microsoft Teams messaging for your workflows, served once and called from anywhere.** The Teams
connector runs as one program, the Outbound Connector, which runs as a Nexus operation and posts
and streams bot messages in Microsoft Teams conversations: it sends messages **out** of Temporal
to Teams, for workflows in any namespace. A workflow names a
conversation, hands over Markdown text, and calls one of six operations — post a message, start a
stream, update it, finish it, post an approval card, or update an existing message. The Outbound
Connector posts as the bot, keeps the Microsoft app credentials out of your workflows, and routes
stream updates to the right process.

```
 your namespace                         connector namespace
┌──────────────────────┐    Nexus     ┌──────────────────────────────────────┐
│ your workflow        │────────────▶ │ TeamsService.postMessage             │
│  postMessage(req)    │              │   app credentials, stream pinning    │
│  (or stream ops)     │ ◀─────────── │   ──▶ Microsoft Teams               │
└──────────────────────┘              └──────────────────────────────────────┘
```

| Operation | What it does in Teams |
|---|---|
| `beginStream` | Opens a native Teams stream (1:1 only). Returns a `StreamHandle`. |
| `updateStream` | Emits Markdown into the stream. |
| `finishStream` | Closes the stream. |
| `postMessage` | Posts Markdown text, or replies to a thread. |
| `postApprovalPrompt` | Posts an Adaptive Card with Approve / Deny buttons. |
| `updateMessage` | Replaces the text of a bot message. |

> **Note:** This connector does not yet match the other connectors' retry and timeout behavior.
> See [Known Gaps](docs/troubleshooting.md#known-gaps).

## The problem it solves

A workflow that needs to post in Teams needs Microsoft app credentials and the Teams SDK, plus
logic to route stream updates back to the right process. Each team doing this tends to write those
pieces independently. The Teams connector centralizes them:

- **Microsoft credentials live only on the Outbound Connector.** Workflows name an operation, not an
  app ID or secret. No Microsoft credential touches workflow history.
- **One endpoint, any namespace and language.** A Go workflow and a Python workflow call the same
  connector through the same Nexus endpoint. Neither needs the Teams SDK.
- **Access is controlled per endpoint.** You decide which namespaces can call which endpoint —
  following the principle of least privilege — without distributing app credentials.
- **Stream pinning is handled.** The Teams SDK's stream object lives in the memory of the process
  that opened it. The Outbound Connector returns a `StreamHandle` that routes `updateStream` and
  `finishStream` to that exact process automatically.

Each operation makes exactly one attempt today; retries are planned. The trade-off is a Nexus call
in front of each Teams operation.

## When to use it

Use it when:

- Workflows post or stream messages in Microsoft Teams, and you want the Microsoft app credentials
  out of your code and workflow history.
- Workflows in several namespaces or languages post to Teams, and you want one place that holds the
  bot credentials.
- You want to control which namespaces can post as the bot, by granting access to a Nexus endpoint
  rather than distributing app credentials.

It is not a fit when:

- You need Teams errors (429, 5xx) retried automatically. Each operation makes one attempt today;
  a failed call fails the operation immediately.
- You need streaming in a channel or group chat. Streaming is 1:1 only; `beginStream` with
  `conversationType` `channel` or `groupChat` is rejected at start.
- You need the posted message's ID returned from `postMessage` or `postApprovalPrompt`. Those
  operations return nothing today.

## FAQ

**Why do I need this? I can write an Activity that posts to Teams myself.**
You can, and for a single workflow that is often enough. The connector is that activity, written
once and shared. The main benefits today are that the Microsoft app credentials live only on the
Outbound Connector — they never touch your code or your workflow history — that one endpoint serves
every namespace and language without each needing the Teams SDK, and that the Outbound Connector
handles the Teams SDK's process-local streams so you do not have to. The trade-off is a Nexus call
in front of each Teams operation. Retries are planned for a future release.

**Can I generate strongly typed clients for this connector?**
Yes. The connector's operations are defined in a contract file, `teams.nexusrpc.yaml`, and a tool
called nexgen turns it into typed request and response classes in Go, Python, TypeScript, and
Java. See [Typed clients](docs/clients.md).

**What Azure and Entra registration do I need?**
You need a Microsoft Entra app registration (which gives you a client ID, tenant ID, and client
secret) and an Azure Bot resource pointing at that app, with the Microsoft Teams channel enabled
and the bot installed in the conversations it will post to. The Outbound Connector only sends
messages; it does not receive them. See [Setup](docs/setup.md#azure-bot-and-entra-app-registration).

**Why does streaming fail in a channel or group chat?**
Microsoft Teams supports native streaming only in personal (1:1) conversations. Calling
`beginStream` with `conversationType` `channel` or `groupChat` fails immediately with
`InvalidTeamsActivityInput` and does not call Teams. Use `postMessage` in those contexts instead.

**What is the stream handle and why must I pass it back unchanged?**
When `beginStream` returns a `StreamHandle`, the handle includes the private task queue of the
Outbound Connector process that opened the stream. The Teams SDK keeps the stream object in that
process's memory; only it can send updates. `updateStream` and `finishStream` use the handle's
`taskQueue` to route the activity to that process. If you modify the handle, or if that process
stops, the next stream update times out in 10 seconds.
See [Stream Pinning](docs/troubleshooting.md#stream-pinning).

**How do approval button clicks get back to me?**
The Outbound Connector embeds `sessionId` in the approval card's `Action.Submit` data as the field
`s`. When a user clicks Approve or Deny, the bot's messaging webhook receives the data —
`{"s": sessionId, "t": toolId, "n": toolName, "a": true|false}`. The Outbound Connector does not receive
clicks; your bot's webhook does. `sessionId` is opaque to the Outbound Connector: pass whatever lets
your webhook route the click back to the right session.

## Documentation

- [Setup](docs/setup.md): prerequisites, Azure Bot and Entra registration, environment variables, and running
  the Outbound Connector. To work out and test the environment variables in a form, run `make configui` and
  open <http://localhost:8090>: its **Test** checks every variable as the Outbound Connector does at startup,
  the connection to Temporal and the Nexus endpoint, and gets a Microsoft Entra token with the bot's tenant
  ID, app ID and password (see [Setup page](docs/setup.md#setup-page)).
- [Usage](docs/usage.md): calling the connector from Go and Python, and the full operation reference.
- [Typed clients](docs/clients.md): the contract, and generating clients for Go, Python, TypeScript, and Java.
- [Errors](docs/errors.md): error types, the retry policy, and approval card button data.
- [How It Works](docs/how-it-works.md): architecture, code structure, and operation lifecycle.
- [Testing](docs/testing.md): test suites, end-to-end tests, and test commands.
- [Troubleshooting](docs/troubleshooting.md): common problems, stream pinning, and known gaps.

AI agents: see [AGENTS.md](AGENTS.md) for how to set up, run, call, and change this connector.

## License

MIT License, please see [LICENSE](LICENSE) for details.
