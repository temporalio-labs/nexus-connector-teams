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

## Guarantees and Limits

- **Auth**: the Entra app's client secret, from the environment ([setup](setup.md#environment-variables)); no secret manager.
- **Errors**: invalid input fails without retrying; Teams errors fail the operation ([errors](errors.md)).
- **Delivery**: one attempt per operation, deduplicated by Nexus request ID; no retries or rate limiting ([Known Gaps](troubleshooting.md#known-gaps)).
- **Encoding and encryption**: JSON payloads with no payload codec, so the connector's namespace stores message text unencrypted; HTTPS to Teams, TLS to Temporal when configured ([setup](setup.md#connecting-to-temporal-cloud)).
- **Limits**: streaming in 1:1 chats only, and streams end with their process ([Stream Pinning](#stream-pinning)).
- **Inbound**: not supported; replies and card clicks go to the bot's webhook ([Known Gaps](troubleshooting.md#known-gaps)).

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

## Stream Pinning

The Teams SDK's stream object lives in the memory of the process that opened it, so only that process
can update or finish the stream. Each Outbound Connector process therefore polls two task queues:

- **Shared queue** (`nexus-connector-teams`, or `NEXUS_TASK_QUEUE`): serves the Nexus endpoint and runs
  `beginStream`, `postMessage`, `postApprovalPrompt` and `updateMessage`.
- **Private queue** (`<shared queue>-stream-<random hex>`, unique per process): runs `updateStream` and
  `finishStream` for the streams this process opened.

`beginStream` returns the private queue in the handle's `taskQueue`, and `updateStream` and
`finishStream` run there with a 10-second schedule-to-start timeout. So you can run as many processes
as you like on one task queue, as long as callers pass the handle back unchanged. If the process stops,
its stream is lost: finish the reply with `postMessage`.

For the code, see [AGENTS.md](../AGENTS.md#how-the-code-works).
