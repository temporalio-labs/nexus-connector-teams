# Errors

## Error Types

| What the caller gets | Cause |
|---|---|
| `HandlerError` `BAD_REQUEST` / `PayloadValidationError` | Input outside the contract: a required field missing or empty, wrong type, or unknown field. The error details list each violation's `path` and `reason`. No activity is started and Teams is not called. |
| `ApplicationError` `InvalidTeamsActivityInput` (non-retryable) | Input fits the contract but can't be executed: `postMessage` with blank text, or `beginStream` in a `channel` or `groupChat`. Teams is not called. |
| `ApplicationError` `ValueError`, "not active on this worker" | `updateStream` or `finishStream` reached a process that is not holding the stream: the stream was already finished, or the handle was modified. |
| Schedule-to-start timeout | `updateStream` or `finishStream` whose stream's Outbound Connector process has stopped. Its private task queue has no poller. |
| Any other `ApplicationError` | An error from the Teams SDK: authentication failure, Bot Framework HTTP error, etc. |

## Retry Policy

Each operation makes exactly one attempt (5-minute start-to-close timeout, maximum attempts 1). This matches
the original harness behavior. Teams calls may already wait inside an attempt to honor `Retry-After`;
retrying a completed post could post the message twice.

A retried Nexus start of the same operation reaches the same activity — its ID is
`teams-<operation>-<Nexus request ID>` — so it does not call Teams again.

The other connectors retry retryable errors with backoff and respect the caller's Nexus timeout; this
connector does not yet. See [Known Gaps](troubleshooting.md#known-gaps).

## Approval Card Button Data

The approval card's buttons send `Action.Submit` data to the bot's messaging webhook:
`{"s": sessionId, "t": toolId, "n": toolName, "a": true|false}`. The Outbound Connector only embeds
`sessionId` in the card; it does not read it and does not receive button clicks. The bot's webhook belongs to whoever owns the bot.
