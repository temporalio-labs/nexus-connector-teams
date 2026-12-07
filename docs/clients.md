# Typed clients

A workflow calls the connector through Nexus by naming a service, an operation, and an input. You
can build that input by hand as JSON, but a typed client is easier: your editor knows the fields,
and a bad request fails in your code, with the field named, before it is sent.

## The contract

The connector's operations are defined in one file, [`teams.nexusrpc.yaml`](../teams.nexusrpc.yaml),
its *contract*. It names the service (`TeamsService`), its operations (`beginStream`,
`updateStream`, `finishStream`, `postMessage`, `postApprovalPrompt`, `updateMessage`), and the
input and output types as JSON Schema. It is the source of truth for what a request may contain;
the Outbound Connector rejects anything it doesn't allow.

## nexgen

[nexgen](https://github.com/temporalio/nexgen) is a code generator from Temporal. Given a contract,
it writes, for one language:

- the input and output types, which check the contract when they are encoded and decoded, and
- a service definition you pass to that language's Nexus client.

It doesn't write the call itself; you still use your Temporal SDK's Nexus client, as in
[Usage](usage.md).

## Python

Python types are generated and committed in this repo, in
`src/nexus_connector_teams/generated/teamsapi`. Import them directly:

```python
from nexus_connector_teams.generated.teamsapi import PostMessageInput, TeamsService
```

Or run `make clients` to generate a standalone copy into `.build/clients/python/teamsapi` and copy
it into your project. [Usage](usage.md#from-a-python-workflow) shows a complete call.

## Go

Go types are not committed. Run `make clients` to generate them into `.build/clients/go/teamsapi`,
then copy the `teamsapi` directory into your module:

```go
import "example.com/yourapp/teamsapi"
```

They need `go.temporal.io/sdk` v1.50 or later and `github.com/nexus-rpc/sdk-go`.
[Usage](usage.md#from-a-go-workflow) shows a complete call.

## Other languages

Download nexgen 0.2.9, the version this repo pins (macOS on Apple silicon shown; the release also
has `x86_64-apple-darwin`, `aarch64-unknown-linux-gnu`, and `x86_64-unknown-linux-gnu`):

```bash
curl --silent --show-error --fail --location \
  https://github.com/temporalio/nexgen/releases/download/v0.2.9/nexgen-v0.2.9-aarch64-apple-darwin.tar.gz \
  | tar --extract --gzip nexgen
```

Then, from your project, with a copy of `teams.nexusrpc.yaml`:

```bash
./nexgen typescript teams.nexusrpc.yaml --output <your src>/teamsapi
./nexgen java       teams.nexusrpc.yaml --package-name io.temporal.connectors.teamsapi \
                    --output <src root>/io/temporal/connectors/teamsapi
```

For Java, the last part of `--package-name` must match the output folder's name.

To see what each language produces without setting up a project, run `make clients` in this repo.
It generates all four into `.build/clients/<language>`, which is not committed.

## Without a generated client

Any Nexus client can send the input as plain JSON. The fields are listed in
[Usage: Operation Reference](usage.md#operation-reference). JSON field names are camelCase. A
request that breaks the contract is rejected with a `PayloadValidationError` listing each
violation's `path` and `reason`.

## When the contract changes

Regenerate your client from the new `teams.nexusrpc.yaml`. The service and operation names on the
wire are pinned in the contract, so a regenerated client keeps reaching the same operation.
