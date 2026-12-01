import asyncio
import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import anyio
from dotenv import load_dotenv
from fastapi.responses import StreamingResponse
from redis import asyncio as redis_async
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from .analysis_checkpoints import STAGES

logger = logging.getLogger(__name__)
REDIS_CHANNEL = "dovideo:task-events"
STREAM_TIMEOUT_SECONDS = 30 * 60
HEARTBEAT_SECONDS = 15
STATES = frozenset(("NOT_STARTED", "QUEUED", "PROCESSING", "COMPLETED", "FAILED"))


class RedisTaskEventSource:
    def __init__(self) -> None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        self.client = redis_async.Redis(
            host=os.getenv("REDIS_HOST", "localhost"), port=int(os.getenv("REDIS_PORT", "6379")),
            db=int(os.getenv("REDIS_DATABASE", "0")), password=os.getenv("REDIS_PASSWORD") or None,
            socket_connect_timeout=3, socket_timeout=3, decode_responses=True,
            retry=Retry(NoBackoff(), 0),
        )
        self.pubsub = self.client.pubsub()
        self.closed = False

    async def subscribe(self) -> None:
        await asyncio.wait_for(self.pubsub.subscribe(REDIS_CHANNEL), timeout=3)
        # SUBSCRIBE sends the command; only the acknowledgement confirms registration.
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            message = await self.pubsub.get_message(
                ignore_subscribe_messages=False, timeout=max(0, deadline - time.monotonic())
            )
            if message and message.get("type") == "subscribe" and message.get("channel") == REDIS_CHANNEL:
                return
        raise RuntimeError("Redis 事件订阅确认超时")

    async def get_message(self, timeout: float) -> str | None:
        # redis.asyncio implements zero as an immediately cancelling timeout;
        # allow its parser one bounded I/O turn when draining pending messages.
        read_timeout = 0.01 if timeout == 0 else timeout
        message = await self.pubsub.get_message(ignore_subscribe_messages=True, timeout=read_timeout)
        return message["data"] if message and message.get("type") == "message" else None

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        with anyio.CancelScope(shield=True):
            try:
                await self.pubsub.aclose()
            finally:
                await self.client.aclose()


def get_task_event_source() -> Callable[[], RedisTaskEventSource]:
    return RedisTaskEventSource


def decode_notification(raw: str, key: str) -> dict | None:
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict) or payload.get("key") != key:
            return None
        event = payload.get("event")
        if not isinstance(event, dict) or event.get("state") not in STATES:
            return None
        if event.get("stage") is not None and event["stage"] not in STAGES:
            return None
        if any(event.get(field) is not None and not isinstance(event[field], str)
               for field in ("result", "message")):
            return None
        return {field: event.get(field) for field in ("state", "result", "message", "stage")}
    except (ValueError, TypeError):
        logger.debug("task_event_notification_invalid")
        return None


def encode_event(event: dict) -> str:
    return "event: task-status\ndata: " + json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n\n"


async def stream_events(source, key: str, initial: dict, is_disconnected):
    started = time.monotonic()
    last_sent = started
    try:
        pending = []
        # Live messages received during the snapshot replace that snapshot. Bound
        # draining so heavy traffic from unrelated tasks cannot delay this response.
        for _ in range(256):
            raw = await source.get_message(timeout=0)
            if raw is None:
                break
            event = decode_notification(raw, key)
            if event is not None:
                pending.append(event)
        for event in pending or [initial]:
            if await is_disconnected():
                return
            yield encode_event(event)
            last_sent = time.monotonic()
            if event["state"] in ("COMPLETED", "FAILED"):
                return

        while not await is_disconnected():
            remaining = STREAM_TIMEOUT_SECONDS - (time.monotonic() - started)
            if remaining <= 0:
                return
            raw = await source.get_message(timeout=min(1.0, remaining))
            event = decode_notification(raw, key) if raw is not None else None
            if event is not None:
                yield encode_event(event)
                last_sent = time.monotonic()
                if event["state"] in ("COMPLETED", "FAILED"):
                    return
            elif time.monotonic() - last_sent >= HEARTBEAT_SECONDS:
                yield ": keep-alive\n\n"
                last_sent = time.monotonic()
    except Exception:
        # End the transport: the existing frontend reconnects and obtains a fresh
        # snapshot rather than silently missing events during a Redis outage.
        logger.warning("analysis_event_stream_disconnected key=%s", key)
    finally:
        with anyio.CancelScope(shield=True):
            await source.close()


class TaskEventResponse(StreamingResponse):
    def __init__(self, source, key: str, initial: dict, is_disconnected) -> None:
        self.source = source
        super().__init__(stream_events(source, key, initial, is_disconnected), media_type="text/event-stream",
                         headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Also covers a disconnect before the async generator is first entered.
            with anyio.CancelScope(shield=True):
                await self.source.close()
