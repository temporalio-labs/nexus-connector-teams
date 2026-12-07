# Troubleshooting

## Common Problems

### The Outbound Connector starts but operations fail immediately

Check that the Nexus endpoint exists and targets the right namespace and task queue:

```bash
temporal operator nexus endpoint get --name teams-endpoint
```

The endpoint must target namespace `connectors` (or `TEMPORAL_NAMESPACE` if set) and task queue
`nexus-connector-teams` (or `NEXUS_TASK_QUEUE` if set).

### A caller workflow never progresses

The caller's own task queue has no worker. Make sure your caller worker is running and polling the queue the
workflow was started on. The endpoint's target namespace and task queue must also match the Outbound
Connector's.

### Teams SDK errors (authentication, 401, 403)

Check `MICROSOFT_APP_ID`, `MICROSOFT_APP_PASSWORD`, and `MICROSOFT_TENANT_ID`. Credentials are not validated
at startup; a wrong ID, password, or tenant appears on the first Teams call. Confirm the bot is installed in
the conversation it is posting to.

### "not active on this worker"

`updateStream` or `finishStream` reached a process that is not holding the stream. Either the stream was
already finished, or the handle was modified. Begin a new stream, or fall back to `postMessage`.

### Schedule-to-start timeout on updateStream / finishStream

The process that opened the stream has stopped. Its private task queue has no poller, so the operation times
out in 10 seconds. Post the remaining reply with `postMessage`.

### The dev server forgets the endpoint on restart

The local dev server does not persist state. After restarting it, recreate the endpoint:

```bash
temporal operator nexus endpoint create \
  --name teams-endpoint \
  --target-namespace connectors \
  --target-task-queue nexus-connector-teams \
  --description-file ./endpoint-description.md
```

## Stream Pinning

The Teams SDK's stream object lives in the memory of the process that opened it. Only that process can update
or finish the stream.

Each Outbound Connector process polls two task queues:

- **Shared queue** (`nexus-connector-teams` or `NEXUS_TASK_QUEUE`): serves the Nexus endpoint. Handles
  `beginStream`, `postMessage`, `postApprovalPrompt`, and `updateMessage` on whichever process picks them up.
- **Private queue** (`<shared queue>-stream-<random hex>`): unique per process, assigned at startup. Handles
  `updateStream` and `finishStream` for streams that this process opened.

`beginStream` returns the private queue in the `StreamHandle`'s `taskQueue` field. `updateStream` and
`finishStream` start their activity on that queue with a 10-second schedule-to-start timeout.

**Always pass the handle back unchanged.** If the process holding the stream stops, its private queue has no
poller, the operation fails after 10 seconds, and the stream cannot be recovered. Fall back to `postMessage`
for the remaining content.

## Streaming Is 1:1 Only

Teams supports native streaming only in personal (1:1) conversations. Calling `beginStream` with
`conversationType` `channel` or `groupChat` (any case) fails immediately with `InvalidTeamsActivityInput`
and does not call Teams. Use `postMessage` in channels and group chats.

## Known Gaps

This connector does not yet match the behavior of the other connectors (`nexus-connector-http`,
`nexus-connector-stripe`):

- **No retries.** Each operation makes one attempt. The other connectors retry retryable errors with backoff,
  respecting the caller's Nexus timeout. Here a Teams 429 or 5xx fails the operation.
- **No rate limiting** across calls, and no caller-timeout handling: the activity's timeouts are fixed,
  regardless of the caller's Nexus timeout.
- **No caller-supplied idempotency key.** A retried Nexus start is deduplicated by activity ID; a second
  Nexus operation for the same message (after a workflow reset, for example) posts again.
- **No startup credential check.** A wrong app ID, password, or tenant appears on the first call, not at
  startup.
- **Streams do not survive a restart of the Outbound Connector.** See [Stream Pinning](#stream-pinning).
- **`postMessage` and `postApprovalPrompt` do not return the new message's ID.**
- **Sending only.** Inbound messages and card clicks go to the bot's webhook, outside this connector.
- **The password is an environment variable.** No secret-manager integration.

## Reference Links

- [Microsoft Teams SDK (`microsoft-teams-apps`)](https://github.com/microsoft/teams-ai)
- [Bot Framework Service URLs](https://learn.microsoft.com/en-us/azure/bot-service/bot-service-channels-reference)
- [Azure Bot resource](https://learn.microsoft.com/en-us/azure/bot-service/bot-service-quickstart-registration)
- [Temporal Nexus documentation](https://docs.temporal.io/nexus)
- [Temporal standalone activities](https://docs.temporal.io/activities)
