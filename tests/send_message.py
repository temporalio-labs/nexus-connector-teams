"""Posts one message through the Nexus endpoint, as a caller in another namespace would, to check a
real setup by eye. It connects like the Outbound Connector (TEMPORAL_* and the profile file), but
in the caller namespace."""

from __future__ import annotations

import asyncio
import sys
import uuid

from temporalio.client import Client
from temporalio.worker import Worker

from caller import RawOperationWorkflow
from nexus_connector_teams.config import temporal_connect_config
from nexus_connector_teams.settings import os_env

USAGE = "usage: uv run python tests/send_message.py <conversation ID> <text> [<namespace>] [<endpoint>]"


async def main(
    conversation_id: str, text: str, namespace: str = "teams-test", endpoint: str = "teams-endpoint"
) -> None:
    config = temporal_connect_config(os_env())
    config["namespace"] = namespace
    client = await Client.connect(**config)
    task_queue = f"teams-send-message-{uuid.uuid4().hex}"
    async with Worker(client, task_queue=task_queue, workflows=[RawOperationWorkflow]):
        await client.execute_workflow(
            RawOperationWorkflow.run,
            args=[
                endpoint,
                "postMessage",
                {"conversationId": conversation_id, "text": text},
            ],
            id=f"send-message-{uuid.uuid4()}",
            task_queue=task_queue,
        )
    print("Posted.")


if __name__ == "__main__":
    if not 3 <= len(sys.argv) <= 5:
        sys.exit(USAGE)
    asyncio.run(main(*sys.argv[1:]))
