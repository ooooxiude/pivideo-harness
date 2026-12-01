"""Managed research SSE is a projection of one exact durable task, not pub/sub."""
import time
import anyio
import json

def encode_event(event):
    return "event: task-status\ndata: " + json.dumps(event,ensure_ascii=False,separators=(",",":")) + "\n\n"

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED"}

async def stream_managed(initial, snapshot, is_disconnected, interval=2.0, timeout=1800):
    started = time.monotonic()
    previous = None
    event = initial
    while not await is_disconnected() and time.monotonic() - started < timeout:
        if event != previous:
            yield encode_event(event)
            previous = event
        else:
            yield ": keep-alive\n\n"
        if event['state'] in TERMINAL:
            return
        await anyio.sleep(interval)
        if await is_disconnected():
            return
        event = await anyio.to_thread.run_sync(snapshot)
