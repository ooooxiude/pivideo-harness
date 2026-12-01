"""RocketMQ 5.x Remoting pull transport using the Python standard library.

The caller must hold exclusive, renewable ownership of this topic/group while
polling (the application worker uses Redis). RocketMQ pull offsets are durable
but are not a queue lock. Delivery is at least once: callbacks must be idempotent.

Protocol reference: Apache RocketMQ rocketmq-all-5.3.4 MessageDecoder,
MessageSysFlag, PullSysFlag, PullMessageProcessor and ConsumerManageProcessor.
Inline TAG subscriptions (sysFlag=4) need no persistent heartbeat channel.
"""

import json
import logging
import os
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event

from app.rocketmq import RocketMQPublisher


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PulledMessage:
    queue_offset: int
    message: dict
    topic: str
    queue_id: int


def decode_messages(data: bytes) -> list[PulledMessage]:
    """Decode concatenated commit-log records; reject malformed framing.

    Legacy/default zlib compression and both host address sizes are supported.
    Other compression types fail closed so an offset can never skip a body that
    this deployment cannot decode. Invalid application JSON becomes a constant
    poison envelope so the handler can durably record/dead-letter it before ack.
    """
    messages = []
    cursor = 0
    try:
        while cursor < len(data):
            size = struct.unpack_from(">i", data, cursor)[0]
            if size < 91 or cursor + size > len(data):
                raise ValueError("RocketMQ 消息长度不合法")
            record = memoryview(data)[cursor:cursor + size]
            magic = struct.unpack_from(">i", record, 4)[0]
            if magic not in (-626843481, -626843477):
                raise ValueError("RocketMQ 消息版本不支持")
            queue_id = struct.unpack_from(">i", record, 12)[0]
            queue_offset = struct.unpack_from(">q", record, 20)[0]
            sysflag = struct.unpack_from(">i", record, 36)[0]
            # Skip born timestamp/host, store timestamp/host, retry count and
            # prepared transaction offset. IPv6 addresses occupy 20, not 8 bytes.
            body_pos = 40 + 8 + (20 if sysflag & 16 else 8)
            body_pos += 8 + (20 if sysflag & 32 else 8) + 4 + 8
            body_size = struct.unpack_from(">i", record, body_pos)[0]
            body_pos += 4
            if body_size < 0 or body_pos + body_size > size:
                raise ValueError("RocketMQ 消息体长度不合法")
            body = bytes(record[body_pos:body_pos + body_size])
            pos = body_pos + body_size
            topic_len_size = 2 if magic == -626843477 else 1
            topic_size = struct.unpack_from(">H" if topic_len_size == 2 else ">B", record, pos)[0]
            pos += topic_len_size
            if pos + topic_size + 2 > size:
                raise ValueError("RocketMQ 主题长度不合法")
            topic = bytes(record[pos:pos + topic_size]).decode("utf-8")
            pos += topic_size
            properties_size = struct.unpack_from(">H", record, pos)[0]
            if pos + 2 + properties_size != size or queue_offset < 0:
                raise ValueError("RocketMQ 消息属性长度或偏移不合法")
            if sysflag & 1:
                compression = (sysflag >> 8) & 7
                if compression not in (0, 3):
                    raise ValueError(f"RocketMQ 压缩格式不支持: {compression}")
                body = zlib.decompress(body)
            try:
                message = json.loads(body)
            except (ValueError, UnicodeError):
                message = None
            if not isinstance(message, dict):
                message = {"invalidMessage": "RocketMQ body must be a JSON object"}
            messages.append(PulledMessage(queue_offset, message, topic, queue_id))
            cursor += size
    except (struct.error, UnicodeError, zlib.error) as exc:
        raise ValueError("RocketMQ 消息解码失败") from exc
    return messages


class RocketMQConsumer(RocketMQPublisher):
    def __init__(self) -> None:
        super().__init__()
        self.group = os.getenv("ROCKETMQ_ANALYSIS_GROUP", os.getenv(
            "ROCKETMQ_CONSUMER_GROUP", "video-analysis-consumer"))
        self.poll_interval = float(os.getenv("ROCKETMQ_POLL_INTERVAL_SECONDS", "1"))
        self.batch_size = int(os.getenv("ROCKETMQ_PULL_BATCH_SIZE", "16"))
        if not self.group or self.poll_interval <= 0 or not 1 <= self.batch_size <= 128:
            raise ValueError("RocketMQ 消费者配置不可用")

    def _queues(self) -> list[tuple[str, str, int]]:
        route, default_route = self._route()
        if default_route:
            return []  # TBW102 is only a producer bootstrap route.
        masters = {broker["brokerName"]: broker.get("brokerAddrs", {}).get("0")
                   for broker in route.get("brokerDatas", [])}
        queues = []
        for queue in route.get("queueDatas", []):
            broker = queue["brokerName"]
            if queue.get("perm", 0) & 4 and masters.get(broker):
                queues.extend((broker, masters[broker], queue_id)
                              for queue_id in range(queue.get("readQueueNums", 0)))
        if not queues:
            raise RuntimeError("RocketMQ 主题没有可读主节点")
        return queues

    @staticmethod
    def _check(header: dict, operation: str) -> None:
        if header.get("code") != 0:
            raise RuntimeError(f"RocketMQ {operation}失败 code={header.get('code')} "
                               f"{header.get('remark', '')}")

    def _fields(self, queue_id: int) -> dict:
        return {"consumerGroup": self.group, "topic": self.topic, "queueId": str(queue_id)}

    def _offset(self, address: str, queue_id: int, code: int) -> int | None:
        fields = self._fields(queue_id)
        if code == 14:
            fields["setZeroIfNotFound"] = "false"
        header, _ = self._request(address, code, fields)
        if code == 14 and header.get("code") == 22:
            return None
        self._check(header, "偏移查询")
        offset = int(header["extFields"]["offset"])
        if offset < 0:
            raise RuntimeError("RocketMQ 偏移不合法")
        return offset

    def _commit(self, address: str, queue_id: int, offset: int) -> None:
        header, _ = self._request(address, 15, {
            **self._fields(queue_id), "commitOffset": str(offset),
        })
        self._check(header, "偏移提交")

    def inspect_offsets(self) -> list[dict]:
        """Read queue backlog without fetching messages, creating groups or acking."""
        result = []
        for broker, address, queue_id in self._queues():
            committed = self._offset(address, queue_id, 14)
            minimum = self._offset(address, queue_id, 31)
            maximum = self._offset(address, queue_id, 30)
            result.append({"brokerName": broker, "queueId": queue_id,
                "committedOffset": committed, "minOffset": minimum, "maxOffset": maximum,
                "pending": max(0, maximum - max(minimum, committed if committed is not None else minimum))})
        return result

    def poll_once(self, handler: Callable[[dict], None], stop_event: Event | None = None) -> int:
        """Poll each queue once; propagate errors and only ack successful callbacks.

        Each poll re-reads the broker's group offset, allowing a new lease owner
        or restarted process to resume safely. A stop during a callback leaves
        that message unacked, including when ownership was revoked mid-callback.
        """
        stopped = stop_event.is_set if stop_event is not None else lambda: False
        consumed = 0
        for _, address, queue_id in self._queues():
            if stopped():
                break
            offset = self._offset(address, queue_id, 14)
            if offset is None:
                offset = self._offset(address, queue_id, 31)
            header, body = self._request(address, 11, {
                **self._fields(queue_id), "queueOffset": str(offset),
                "maxMsgNums": str(self.batch_size), "maxMsgBytes": str(4 * 1024 * 1024),
                "sysFlag": "4", "commitOffset": "0", "suspendTimeoutMillis": "0",
                "subscription": "*", "subVersion": "0", "expressionType": "TAG",
            })
            code = header.get("code")
            if code in (19, 20, 21):  # empty, unmatched/removed, or offset moved
                next_offset = int(header["extFields"]["nextBeginOffset"])
                if next_offset < 0:
                    raise RuntimeError("RocketMQ 下一偏移不合法")
                if next_offset != offset and not stopped():
                    self._commit(address, queue_id, next_offset)
                continue
            self._check(header, "消息拉取")
            messages = decode_messages(body)
            previous = offset - 1
            for item in messages:
                if item.topic != self.topic or item.queue_id != queue_id or item.queue_offset <= previous:
                    raise ValueError("RocketMQ 消息与请求队列或偏移不匹配")
                previous = item.queue_offset
            for item in messages:
                if stopped():
                    return consumed
                handler(item.message)
                if stopped():
                    return consumed
                self._commit(address, queue_id, item.queue_offset + 1)
                consumed += 1
        return consumed

    def run(self, handler: Callable[[dict], None], stop_event: Event) -> None:
        """Consume until stopped; transient callback/broker failures remain pending."""
        while not stop_event.is_set():
            try:
                consumed = self.poll_once(handler, stop_event)
            except Exception:
                logger.exception("RocketMQ 消费失败，保留偏移等待重试")
                consumed = 0
            if not consumed:
                stop_event.wait(self.poll_interval)
