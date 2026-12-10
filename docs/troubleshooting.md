# Troubleshooting

## Common Problems

### The Outbound Connector exits at startup

It prints one report listing every problem: missing `MICROSOFT_*` variables, Temporal configuration
errors, or a failed connection to Temporal. Fix each one it names; the [setup page](setup.md#setup-page)
tests your values before you start it.

### Operations fail immediately, or a caller workflow never progresses

Check that the Nexus endpoint exists and targets the Outbound Connector's namespace (`connectors`, or
`TEMPORAL_NAMESPACE`) and task queue (`nexus-connector-teams`, or `NEXUS_TASK_QUEUE`):

```bash
temporal operator nexus endpoint get --name teams-endpoint
```

If the endpoint is right, check that a worker of yours is polling the caller workflow's own task queue.

The local dev server forgets the endpoint when it restarts; create it again
([Create the Nexus Endpoint](setup.md#create-the-nexus-endpoint)).

### Authentication errors (401, 403) on the first call

Credentials aren't checked at startup, so a wrong `MICROSOFT_APP_ID`, `MICROSOFT_APP_PASSWORD` or
`MICROSOFT_TENANT_ID` shows up on the first Teams call. Run the [setup page](setup.md#setup-page)'s Test,
which names the variable to fix. Also confirm the bot is installed in the conversation it posts to.

### `InvalidTeamsActivityInput`

`beginStream` was called in a `channel` or `groupChat`, where Teams can't stream: use `postMessage`
there. Or `postMessage` was sent blank text.

### `updateStream` or `finishStream` fails

- **"not active on this worker"**: the stream was already finished, or the handle was changed. Pass the
  handle back exactly as `beginStream` returned it, or begin a new stream.
- **Schedule-to-start timeout** (after 10 seconds): the Outbound Connector process that opened the stream
  has stopped, and the stream is gone. Post the rest of the reply with `postMessage`.

See [Stream Pinning](how-it-works.md#stream-pinning) for why.

## Logs

The Outbound Connector logs to stderr, one line per operation (`Teams operation completed` or `Teams
operation failed`, never with message text). Set `LOG_LEVEL` and `LOG_FORMAT`; see
[setup](setup.md#environment-variables).

## Known Gaps

Unlike the other connectors (`nexus-connector-http`, `nexus-connector-stripe`):

- **No retries.** Each operation makes one attempt, so a Teams 429 or 5xx fails it.
- **No rate limiting**, and the activity's timeouts are fixed regardless of the caller's Nexus timeout.
- **No caller-supplied idempotency key.** A retried Nexus start doesn't post twice, but a second operation
  for the same message (after a workflow reset, for example) does.
- **Streams don't survive a restart** of the Outbound Connector.
- **`postMessage` and `postApprovalPrompt` don't return the new message's ID.**
- **Sending only.** Inbound messages and card clicks go to the bot's webhook.
- **The password is an environment variable**, with no secret-manager integration.

## Reference Links

- [Microsoft Teams SDK (`microsoft-teams-apps`)](https://github.com/microsoft/teams-ai)
- [Bot Framework Service URLs](https://learn.microsoft.com/en-us/azure/bot-service/bot-service-channels-reference)
- [Azure Bot resource](https://learn.microsoft.com/en-us/azure/bot-service/bot-service-quickstart-registration)
- [Temporal Nexus documentation](https://docs.temporal.io/nexus)
