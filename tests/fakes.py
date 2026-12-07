"""Fake Teams SDK clients, so tests run without Microsoft credentials or network access."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from microsoft_teams.api import ConversationReference

from nexus_connector_teams.platform import TeamsPlatform


@dataclass
class Sent:
    id: str


class FakeActivityOperations:
    def __init__(self, calls: list[tuple[Any, ...]], conversation_id: str) -> None:
        self.calls = calls
        self.conversation_id = conversation_id

    async def create(self, activity: object) -> Sent:
        self.calls.append(("create", self.conversation_id, activity))
        return Sent("activity-1")

    async def reply(self, activity_id: str, activity: object) -> Sent:
        self.calls.append(("reply", self.conversation_id, activity_id, activity))
        return Sent("reply-1")

    async def update(self, activity_id: str, activity: object) -> Sent:
        self.calls.append(("update", self.conversation_id, activity_id, activity))
        return Sent(activity_id)


class FakeConversations:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def activities(self, conversation_id: str) -> FakeActivityOperations:
        return FakeActivityOperations(self.calls, conversation_id)


@dataclass
class FakeApi:
    conversations: FakeConversations


class FakeStream:
    def __init__(self, stream_id: str, reference: ConversationReference) -> None:
        self.stream_id = stream_id
        self.reference = reference
        self.canceled = False
        self.calls: list[tuple[Any, ...]] = []
        self._chunk_handler: Callable[[object], Coroutine[Any, Any, None]] | None = None

    def on_chunk(self, handler: Callable[[object], Coroutine[Any, Any, None]]) -> None:
        self._chunk_handler = handler

    def update(self, text: str) -> None:
        self.calls.append(("update", text))
        assert self._chunk_handler is not None
        asyncio.get_running_loop().create_task(self._chunk_handler(Sent(self.stream_id)))

    def emit(self, activity: object) -> None:
        self.calls.append(("emit", activity))

    async def close(self) -> Sent:
        self.calls.append(("close",))
        return Sent(self.stream_id)


@dataclass
class FakeTeams:
    """A TeamsPlatform wired to fakes, as one connector process would have it."""

    platform: TeamsPlatform
    conversations: FakeConversations
    streams: list[FakeStream] = field(default_factory=list[FakeStream])


def fake_teams(worker_task_queue: str = "teams-worker-1", stream_ids: itertools.count[int] | None = None) -> FakeTeams:
    conversations = FakeConversations()
    ids = stream_ids if stream_ids is not None else itertools.count(1)
    streams: list[FakeStream] = []

    def stream_factory(_api: object, reference: ConversationReference) -> FakeStream:
        stream = FakeStream(f"stream-{next(ids)}", reference)
        streams.append(stream)
        return stream

    platform = TeamsPlatform(
        app_id="bot-1",
        default_service_url="https://default.test/teams/",
        api_factory=lambda _service_url: FakeApi(conversations),
        worker_task_queue=worker_task_queue,
        stream_factory=stream_factory,
    )
    return FakeTeams(platform=platform, conversations=conversations, streams=streams)
