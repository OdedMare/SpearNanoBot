import asyncio
import os
import sqlite3
import subprocess
from unittest.mock import AsyncMock, MagicMock

import pytest

from nanobot.agent.tools.context import RequestContext, request_context
from nanobot.agent.tools.message import MessageTool
from nanobot.bus.delivery import (
    DELIVERY_RUN_META,
    ChannelNotReadyError,
    DeliveryRequest,
)
from nanobot.bus.events import OutboundMessage
from nanobot.bus.outbound_events import ProgressEvent
from nanobot.bus.queue import MessageBus
from nanobot.channels import outbox as outbox_module
from nanobot.channels.base import BaseChannel
from nanobot.channels.manager import ChannelManager
from nanobot.channels.outbox import DeliveryOutbox
from nanobot.config.schema import Config
from nanobot.runtime_admission import RuntimeBusyError, RuntimeMaintenanceError
from nanobot.session.manager import SessionManager


def rows(outbox):
    with sqlite3.connect(outbox.path) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM deliveries ORDER BY created")]


def make_manager(tmp_path, sessions=None):
    config = Config.model_validate({"channels": {
        "websocket": {"enabled": False}, "sendProgress": False, "sendToolHints": False,
    }})
    bus = MessageBus()
    manager = ChannelManager(config, bus, config_path=tmp_path / "config.json", session_manager=sessions)
    return manager


def message(channel="whatsapp", content="result", generation=None):
    return OutboundMessage(channel, "synthetic", content,
                           delivery=DeliveryRequest("run-1", "whatsapp:synthetic", generation))


async def drain(manager):
    async with asyncio.timeout(5):
        while manager.bus.outbound_size or manager._outbound_tasks:
            await asyncio.sleep(0.01)


async def test_gateway_parking_and_recovery_busy_admission(tmp_path, monkeypatch):
    c1 = tmp_path / "parked"
    c1.mkdir()
    manager = make_manager(c1)
    try:
        with manager.bus.admission.pause_before_start():
            manager._dispatch_task = asyncio.create_task(manager._dispatch_outbound())
            await asyncio.sleep(0)
            assert not manager._outbox.path.exists()
            with pytest.raises(RuntimeMaintenanceError):
                await manager.bus.publish_outbound(message())
            with pytest.raises(RuntimeMaintenanceError):
                await manager._recover_scheduled()
            assert not manager._outbox.path.exists()
            assert manager.bus.outbound_size == 0
        await manager.bus.publish_outbound(message())
        assert manager._outbox.path.exists()
    finally:
        await manager.stop_all()

    c2 = tmp_path / "busy_slot"
    c2.mkdir()
    manager2 = make_manager(c2)
    channel = MagicMock(spec=BaseChannel, send=AsyncMock(), stop=AsyncMock())
    channel.has_pending_delivery = False
    manager2.channels["whatsapp"] = channel
    manager2._outbox.record(message())
    manager2._outbound_slots = asyncio.Semaphore(0)
    queued = asyncio.Event()
    queue = manager2._queue_outbound

    async def wait_for_slot(ch, msg):
        queued.set()
        await queue(ch, msg)

    with monkeypatch.context() as mp:
        mp.setattr(manager2, "_queue_outbound", wait_for_slot)
        recovery = asyncio.create_task(manager2._recover_scheduled())
        try:
            await asyncio.wait_for(queued.wait(), 2)
            assert not manager2._outbound_tasks
            with pytest.raises(RuntimeBusyError):
                with manager2.bus.admission.pause_if_idle(lambda: False):
                    pytest.fail("Durable recovery was admitted during maintenance")
            manager2._outbound_slots.release()
            await asyncio.wait_for(recovery, 2)
            await drain(manager2)
            channel.send.assert_awaited_once()
            assert rows(manager2._outbox)[0]["status"] == "sent"
        finally:
            recovery.cancel()
            await asyncio.gather(recovery, return_exceptions=True)
            await manager2.stop_all()


async def test_outbox_delivery_semantics_ordering_bounds_and_recovery(tmp_path, monkeypatch):
    for idx, failure in enumerate((TimeoutError("response lost"), asyncio.CancelledError())):
        c_dir = tmp_path / f"uncertain_{idx}"
        c_dir.mkdir()
        manager = make_manager(c_dir)
        channel = MagicMock(spec=BaseChannel)
        channel.send = AsyncMock(side_effect=failure)
        msg = message()
        await manager.bus.publish_outbound(msg)
        if isinstance(failure, asyncio.CancelledError):
            with pytest.raises(asyncio.CancelledError):
                await manager._send_scheduled(channel, msg)
        else:
            await manager._send_scheduled(channel, msg)
        assert rows(manager._outbox)[0]["status"] == "unknown"
        assert DeliveryOutbox(manager._outbox.path).ready() == []
        channel.send.assert_awaited_once()

    c_bcast = tmp_path / "broadcast"
    c_bcast.mkdir()
    with monkeypatch.context() as mp:
        mp.setattr(outbox_module, "RETRY_SECONDS", 0)
        manager = make_manager(c_bcast)
        tool = MessageTool(send_callback=manager.bus.publish_outbound, workspace=c_bcast)
        with request_context(RequestContext(
            "telegram", "source", session_key="telegram:source", metadata={
                DELIVERY_RUN_META: "run-1", "message_thread_id": 42, "message_id": "parent",
            },
        )):
            for ch in ("slack", "whatsapp"):
                assert str(await tool.execute(content="result", channel=ch, chat_id="target")).startswith("Message queued")
        messages = [manager.bus.outbound.get_nowait() for _ in range(2)]
        assert all(msg.metadata == {} for msg in messages)
        assert len({msg.delivery_id for msg in messages}) == 2
        healthy = MagicMock(spec=BaseChannel, send=AsyncMock())
        offline = MagicMock(spec=BaseChannel, send=AsyncMock(side_effect=ChannelNotReadyError()))
        await manager._send_scheduled(healthy, messages[0])
        await manager._send_scheduled(offline, messages[1])
        assert [row["status"] for row in rows(manager._outbox)] == ["sent", "pending"]
        assert [msg.channel for msg in manager._outbox.ready()] == ["whatsapp"]

    c_restart = tmp_path / "restart"
    c_restart.mkdir()
    manager = make_manager(c_restart)
    pending, inflight = message(), message(content="second")
    pending.sent = asyncio.get_running_loop().create_future()
    inflight.chat_id = "other-destination"
    await manager.bus.publish_outbound(pending)
    await manager.bus.publish_outbound(inflight)
    assert manager._outbox.claim(inflight)
    restarted = DeliveryOutbox(manager._outbox.path)
    [restored] = restarted.ready()
    assert restored.delivery_id == pending.delivery_id
    assert restored.sent is None and not pending.sent.done()
    assert [row["status"] for row in rows(restarted)] == ["pending", "unknown"]

    c_bounds = tmp_path / "bounds"
    c_bounds.mkdir()
    with monkeypatch.context() as mp:
        manager = make_manager(c_bounds)
        mp.setattr(outbox_module, "MAX_PENDING", 1)
        event = message()
        event.event = ProgressEvent(tool_hint=True)
        await manager.bus.publish_outbound(event)
        await manager.bus.publish_outbound(OutboundMessage("slack", "synthetic", "ordinary reply"))
        assert not manager._outbox.path.exists()
        first = message()
        await manager.bus.publish_outbound(first)
        with pytest.raises(RuntimeError, match="queue is full"):
            await manager.bus.publish_outbound(message(content="second"))
        with pytest.raises(ValueError, match="1 MiB"):
            await manager.bus.publish_outbound(message(content="a" * (1024 * 1024)))
        mp.setattr(outbox_module, "MAX_AGE_SECONDS", 0)
        assert manager._outbox.ready() == []
        assert rows(manager._outbox)[0]["error"] == "expired"
        assert not manager._outbox.claim(first)
        if os.name != "nt":
            assert manager._outbox.path.stat().st_mode & 0o777 == 0o600

    c_order = tmp_path / "order"
    c_order.mkdir()
    with monkeypatch.context() as mp:
        mp.setattr(outbox_module, "RETRY_SECONDS", 0)
        manager = make_manager(c_order)
        first, second, other = message(content="first"), message(content="second"), message(content="other")
        other.chat_id = "another-chat"
        for msg in (first, second, other):
            await manager.bus.publish_outbound(msg)
            await manager.bus.consume_outbound()
        channel = MagicMock(spec=BaseChannel, send=AsyncMock(side_effect=ChannelNotReadyError()))
        await manager._send_scheduled(channel, first)
        channel.send.side_effect = None
        await manager._send_scheduled(channel, second)
        await manager._send_scheduled(channel, other)
        assert [call.args[0].content for call in channel.send.await_args_list] == ["first", "other"]
        manager.channels["whatsapp"] = channel
        await manager._recover_scheduled()
        await drain(manager)
        assert [call.args[0].content for call in channel.send.await_args_list] == ["first", "other", "first", "second"]
        manager._outbox.finish(first, "failed", "channel_disabled")
        assert all(row["status"] == "sent" for row in rows(manager._outbox))

    original = tmp_path / "original"
    manager = make_manager(original)
    await manager.bus.publish_outbound(message())
    moved = tmp_path / "moved"
    original.rename(moved)
    restarted_mgr = make_manager(moved)
    await restarted_mgr._recover_scheduled()
    assert rows(restarted_mgr._outbox)[0]["error"] == "channel_disabled"
    assert not original.exists()


async def test_scheduled_delivery_security_invariants_and_unavailable_adapters(tmp_path, monkeypatch):
    for operation in ("delete", "reset"):
        case_dir = tmp_path / f"session_{operation}"
        case_dir.mkdir()
        workspace = case_dir / "workspace"
        workspace.mkdir()
        sessions = SessionManager(workspace, sessions_root=case_dir / "sessions")
        session = await sessions.state.get("whatsapp:synthetic")
        manager = make_manager(case_dir, sessions)
        channel = MagicMock(spec=BaseChannel, send=AsyncMock())
        msg = message(generation=session.generation)
        try:
            await manager.bus.publish_outbound(msg)
            await getattr(sessions.state, operation)(session.key)
            await manager._send_scheduled(channel, msg)
            channel.send.assert_not_called()
            assert rows(manager._outbox)[0]["error"] == "session_replaced", operation
        finally:
            await sessions.state.aclose()

    c_attach = tmp_path / "attachment_boundary"
    c_attach.mkdir()
    workspace = c_attach / "workspace"
    workspace.mkdir()
    sessions = SessionManager(workspace, sessions_root=c_attach / "sessions")
    session = await sessions.state.get("whatsapp:synthetic")
    manager = make_manager(c_attach, sessions)
    manager.config.agents.defaults.workspace = str(workspace)
    manager.config.tools.restrict_to_workspace = True
    reports = workspace / "reports"
    reports.mkdir()
    attachment = reports / "report.txt"
    attachment.write_text("report")
    msg = message(generation=session.generation)
    msg.media = [str(attachment)]
    channel = MagicMock(spec=BaseChannel, send=AsyncMock())
    try:
        await manager.bus.publish_outbound(msg)
        attachment.unlink()
        reports.rmdir()
        private = c_attach / "private"
        private.mkdir()
        (private / "report.txt").write_text("not authorized")
        if os.name == "nt":
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(reports), str(private)],
                check=True, capture_output=True,
            )
        else:
            reports.symlink_to(private, target_is_directory=True)
        await manager._send_scheduled(channel, msg)
        channel.send.assert_not_called()
        assert rows(manager._outbox)[0]["error"] == "attachment_access_denied"
    finally:
        await sessions.state.aclose()
