# Usage

The Outbound Connector serves `TeamsService` as a Nexus service. Workflows in any namespace and any SDK can
call it through the Nexus endpoint.

## Operation Reference

| Operation | Required inputs | Output | Notes |
|---|---|---|---|
| `beginStream` | `conversationId` | `StreamHandle` | 1:1 only. Opens a Teams stream, sends `text` (default `Thinking...`) as the first chunk. |
| `updateStream` | `handle`, `delta` | — | Appends Markdown to the stream. Empty `delta` is a no-op. |
| `finishStream` | `handle` | — | Closes the stream and makes its text the final message. |
| `postMessage` | `conversationId`, `text` | — | Posts Markdown, or replies to `threadId`. |
| `postApprovalPrompt` | `conversationId`, `toolId`, `toolName`, `toolInput`, `sessionId` | — | Posts an Approve / Deny Adaptive Card (1.4). |
| `updateMessage` | `conversationId`, `messageId`, `text` | — | Replaces the text of a bot message. |

`serviceUrl` defaults to `TEAMS_SERVICE_URL`; `channelId` defaults to `msteams`. Every other optional string
may be omitted. The full schema and all field descriptions are in
[`teams.nexusrpc.yaml`](../teams.nexusrpc.yaml).

The **`StreamHandle`** is `{id, conversationId, transportMode, taskQueue}`. Pass it to `updateStream` and
`finishStream` exactly as `beginStream` returned it — its `taskQueue` routes updates to the process holding
the stream. See [Stream Pinning](troubleshooting.md#stream-pinning).

## From a Go Workflow

Generate the Go types with nexgen (see [Other Languages](#typed-clients-and-other-languages)), or run `make clients` here and
copy `.build/clients/go/teamsapi` into your module. They need `go.temporal.io/sdk` v1.50 or later and
`github.com/nexus-rpc/sdk-go`.

```go
import (
    "time"

    "example.com/yourapp/teamsapi"
    "go.temporal.io/sdk/workflow"
)

// ReplyWorkflow streams a reply into a 1:1 Teams conversation through the connector.
func ReplyWorkflow(ctx workflow.Context, conversationID, serviceURL string, chunks []string) error {
    teams := workflow.NewNexusClient("teams-endpoint", teamsapi.TeamsService.ServiceName)
    opts := workflow.NexusOperationOptions{ScheduleToCloseTimeout: 10 * time.Minute}

    var handle teamsapi.StreamHandle
    if err := teams.ExecuteOperation(ctx, teamsapi.TeamsService.BeginStream, teamsapi.BeginStreamInput{
        ConversationID:   conversationID,
        ConversationType: new("personal"),
        ServiceUrl:       new(serviceURL),
    }, opts).Get(ctx, &handle); err != nil {
        return err
    }
    for _, chunk := range chunks {
        // Pass the handle back unchanged: its TaskQueue routes the update to the process
        // that holds the stream in memory.
        if err := teams.ExecuteOperation(ctx, teamsapi.TeamsService.UpdateStream, teamsapi.UpdateStreamInput{
            Handle: handle,
            Delta:  new(chunk),
        }, opts).Get(ctx, nil); err != nil {
            return err
        }
    }
    return teams.ExecuteOperation(ctx, teamsapi.TeamsService.FinishStream,
        teamsapi.FinishStreamInput{Handle: handle}, opts).Get(ctx, nil)
}
```

Optional fields are pointers (`new(...)` requires Go 1.26; on older Go, take the address of a local
variable). The other operations work the same way with `PostMessageInput`, `PostApprovalPromptInput`, and
`UpdateMessageInput`; they return nothing, so `.Get(ctx, nil)`.

## From a Python Workflow

The Python types are this repository's `src/nexus_connector_teams/generated/teamsapi`, or
`.build/clients/python/teamsapi` after `make clients`. They need `temporalio` 1.35 or later.

```python
from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from teamsapi import PostMessageInput, TeamsService


@workflow.defn
class NotifyWorkflow:
    @workflow.run
    async def run(self, conversation_id: str, text: str) -> None:
        teams = workflow.create_nexus_client(service=TeamsService, endpoint="teams-endpoint")
        await teams.execute_operation(
            TeamsService.post_message,
            PostMessageInput(conversation_id=conversation_id, text=text),
        )
```

[`tests/caller.py`](../tests/caller.py) has workflows that call every operation, including a stream.

## Typed Clients and Other Languages

The connector's contract, `teams.nexusrpc.yaml`, can generate typed request and response classes
for Go, Python, TypeScript, and Java. See [Typed clients](clients.md) for the generated packages,
how to run nexgen yourself, and how to call the connector without a generated client.
