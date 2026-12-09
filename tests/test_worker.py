import asyncio
import runpy
from typing import Any

import pytest

import nexus_connector_teams.worker as worker_module
from nexus_connector_teams.config import Settings
from nexus_connector_teams.worker import main, stream_task_queue


def test_module_execution_runs_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(coroutine: Any) -> None:
        calls.append(coroutine)
        coroutine.close()

    monkeypatch.setattr(asyncio, "run", fake_run)
    with pytest.warns(RuntimeWarning, match="found in sys.modules"):
        runpy.run_module("nexus_connector_teams.worker", run_name="__main__")

    assert len(calls) == 1


# worker.py: stream_task_queue generates a unique private queue name
def test_stream_task_queue_format() -> None:
    q = stream_task_queue("nexus-connector-teams")
    assert q.startswith("nexus-connector-teams-stream-")
    # uuid4().hex is 32 hex chars
    assert len(q) == len("nexus-connector-teams-stream-") + 32


def test_stream_task_queue_is_unique() -> None:
    assert stream_task_queue("q") != stream_task_queue("q")


# worker.py main(): both config problems and Temporal connect failures are reported together
async def test_main_reports_config_and_temporal_problems_together(monkeypatch: pytest.MonkeyPatch) -> None:
    # os_env returns empty dict → Settings.from_env raises for missing MICROSOFT_* vars
    monkeypatch.setattr(worker_module, "os_env", lambda: {})

    # temporal_connect_config returns a valid config (doesn't raise on empty env)
    # but Client.connect fails
    async def fail_connect(**kwargs: Any) -> Any:
        raise OSError("connection refused to 127.0.0.1:1")

    monkeypatch.setattr(worker_module.Client, "connect", staticmethod(fail_connect))

    with pytest.raises(SystemExit) as exc:
        await main()

    message = str(exc.value)
    assert "The Outbound Connector can't start" in message
    assert "Invalid Outbound Connector configuration" in message
    assert "MICROSOFT_TENANT_ID is required" in message
    assert "Failed to connect to Temporal" in message


# worker.py main(): only config problems, Temporal config load also raises
async def test_main_reports_temporal_config_load_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker_module, "os_env", lambda: {})

    def fail_config(env: Any) -> Any:
        raise ValueError("bad temporal config")

    monkeypatch.setattr(worker_module, "temporal_connect_config", fail_config)

    with pytest.raises(SystemExit) as exc:
        await main()

    message = str(exc.value)
    assert "Failed to load Temporal client configuration" in message
    assert "bad temporal config" in message


# worker.py main(): starts workers, logs startup message, calls app.stop() in finally
async def test_main_starts_workers_and_stops_app_in_finally(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        microsoft_tenant_id="tenant-1",
        microsoft_app_id="app-1",
        microsoft_app_password="pass",
    )

    app_stopped: list[bool] = []

    class FakeApp:
        async def initialize(self) -> None:
            pass

        async def stop(self) -> None:
            app_stopped.append(True)

    class FakePlatform:
        worker_task_queue = "test-stream-queue"
        app = FakeApp()

    class FakeWorker:
        async def run(self) -> None:
            raise RuntimeError("worker stopped for test")

    class FakeClient:
        namespace = "test"

    async def fake_connect(**kwargs: Any) -> Any:
        return FakeClient()

    monkeypatch.setattr(worker_module, "os_env", lambda: {})
    monkeypatch.setattr(worker_module.Settings, "from_env", staticmethod(lambda env: settings))
    monkeypatch.setattr(
        worker_module,
        "temporal_connect_config",
        lambda env: {"target_host": "localhost:7233", "namespace": "test"},
    )
    monkeypatch.setattr(worker_module.Client, "connect", staticmethod(fake_connect))
    monkeypatch.setattr(worker_module, "new_platform", lambda s, q: FakePlatform())
    monkeypatch.setattr(worker_module, "new_workers", lambda client, tq, platform: (FakeWorker(), FakeWorker()))

    # TaskGroup raises ExceptionGroup when workers fail
    with pytest.raises(ExceptionGroup):
        await main()

    # app.stop() must be called in finally even when workers raise
    assert app_stopped == [True]


# worker.py main(): startup log line is emitted after a successful start
async def test_main_emits_startup_log(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    settings = Settings(
        microsoft_tenant_id="tenant-1",
        microsoft_app_id="app-42",
        microsoft_app_password="pass",
    )

    class FakePlatformNoApp:
        worker_task_queue = "test-stream-queue"
        app = None

    class FakeWorker:
        async def run(self) -> None:
            raise RuntimeError("stop")

    class FakeClientNoApp:
        namespace = "connectors"

    async def fake_connect_no_app(**kwargs: Any) -> Any:
        return FakeClientNoApp()

    monkeypatch.setattr(worker_module, "os_env", lambda: {})
    monkeypatch.setattr(worker_module.Settings, "from_env", staticmethod(lambda env: settings))
    monkeypatch.setattr(
        worker_module,
        "temporal_connect_config",
        lambda env: {"target_host": "localhost:7233", "namespace": "connectors"},
    )
    monkeypatch.setattr(worker_module.Client, "connect", staticmethod(fake_connect_no_app))
    monkeypatch.setattr(worker_module, "new_platform", lambda s, q: FakePlatformNoApp())
    monkeypatch.setattr(worker_module, "new_workers", lambda client, tq, platform: (FakeWorker(), FakeWorker()))

    with caplog.at_level(logging.INFO, logger="nexus_connector_teams.worker"):
        with pytest.raises(ExceptionGroup):
            await main()

    assert any("Serving TeamsService for app app-42" in r.message for r in caplog.records)
    assert any("tenant-1" in r.message for r in caplog.records)
