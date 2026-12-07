# Microsoft Teams Connector

Posts and streams bot messages in Microsoft Teams as the connector's bot (one Azure Bot / Entra
app). The `TeamsService` service has six operations:

- `beginStream` opens a native Teams stream, a reply that grows in place, in a 1:1 (personal)
  conversation, and returns a stream handle. Streaming in channels and group chats is refused.
- `updateStream` appends Markdown to the stream, and `finishStream` closes it. Pass them the
  handle from `beginStream` unchanged: it routes them to the Outbound Connector process that
  holds the stream.
- `postMessage` posts a Markdown message, or replies in a thread.
- `postApprovalPrompt` posts an Adaptive Card with Approve and Deny buttons for a tool call.
- `updateMessage` replaces the text of a message the bot posted, such as an answered card.

Each operation calls Teams once and is not retried. Requests the Outbound Connector can't
carry out (blank text, streaming outside a 1:1 conversation) fail with an `ApplicationError` of type
`InvalidTeamsActivityInput`; input outside the contract fails with `PayloadValidationError`.
