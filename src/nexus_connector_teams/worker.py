"""Process lifecycle for the Outbound Connector. Its settings are in config.py."""

from __future__ import annotations

import asyncio
import logging
import sys
from uuid import uuid4

from temporalio.client import Client
from temporalio.envconfig import ClientConnectConfig
from temporalio.worker import Worker

from . import logs
from .activities import TeamsActivities
from .config import Settings, temporal_connect_config
from .platform import TeamsPlatform
from .service import TeamsServiceHandler
from .settings import os_env
from .teams import new_platform

logger = logging.getLogger(__name__)


def _indent(s: str) -> str:
    """Prefix each line with '  - ', matching the Go connector's error report format."""
    return "  - " + s.replace("\n", "\n  - ")


def stream_task_queue(task_queue: str) -> str:
    """This process's private queue for the streams it opens."""
    return f"{task_queue}-stream-{uuid4().hex}"


def new_workers(client: Client, task_queue: str, platform: TeamsPlatform) -> tuple[Worker, Worker]:
    """The two workers one process runs.

    The shared worker serves the Nexus service on `task_queue`, which the Nexus endpoint targets,
    and runs the activities any process can run. The stream worker polls `platform`'s private
    queue and runs updateStream and finishStream for the streams this process opened.
    """
    activities = TeamsActivities(platform)
    shared = Worker(
        client,
        task_queue=task_queue,
        nexus_service_handlers=[TeamsServiceHandler(activities)],
        activities=[
            activities.begin_stream,
            activities.post_message,
            activities.post_approval_prompt,
            activities.update_message,
        ],
    )
    stream = Worker(
        client,
        task_queue=platform.worker_task_queue,
        activities=[activities.update_stream, activities.finish_stream],
    )
    return shared, stream


async def main() -> None:
    # Check the Outbound Connector's configuration and Temporal connectivity independently so one run reports
    # every problem rather than only the first.
    problems: list[str] = []

    env = os_env()
    settings: Settings | None = None
    try:
        settings = Settings.from_env(env)
    except ValueError as e:
        problems.append(f"Invalid Outbound Connector configuration:\n{_indent(str(e))}")
    logs.configure(settings.log_level if settings else logging.INFO, settings.log_format if settings else "text")

    connect_config: ClientConnectConfig | None = None
    try:
        connect_config = temporal_connect_config(env)
    except Exception as e:
        problems.append(f"Failed to load Temporal client configuration:\n{_indent(str(e))}")

    temporal: Client | None = None
    if connect_config is not None:
        try:
            temporal = await Client.connect(**connect_config)
        except Exception as e:
            problems.append(f"Failed to connect to Temporal:\n{_indent(str(e))}")

    if problems:
        sys.exit("The Outbound Connector can't start:\n" + "\n".join(problems))

    assert settings is not None
    assert connect_config is not None
    assert temporal is not None

    platform = new_platform(settings, stream_task_queue(settings.task_queue))
    if platform.app is not None:
        await platform.app.initialize()

    shared_worker, stream_worker = new_workers(temporal, settings.task_queue, platform)
    logger.info(
        "Serving TeamsService for app %s (tenant %s) in namespace %r at %s, on task queue %r; "
        "streams this process opens run on %r",
        settings.microsoft_app_id,
        settings.microsoft_tenant_id,
        temporal.namespace,
        connect_config.get("target_host"),
        settings.task_queue,
        platform.worker_task_queue,
    )
    try:
        async with asyncio.TaskGroup() as task_group:
            task_group.create_task(shared_worker.run())
            task_group.create_task(stream_worker.run())
    finally:
        if platform.app is not None:
            await platform.app.stop()


def run() -> None:
    asyncio.run(main())


if __name__ == "__main__":
    run()
