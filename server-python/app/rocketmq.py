"""Synchronous JSON producer for this project's RocketMQ 5.x remoting broker."""

import json
import os
import random
import socket
import struct
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from dotenv import load_dotenv


class RocketMQPublisher:
    def __init__(self) -> None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        self.nameservers = [item.strip() for item in os.getenv(
            "ROCKETMQ_NAME_SERVER", "127.0.0.1:9876"
        ).split(";") if item.strip()]
        self.topic = os.getenv("ROCKETMQ_ANALYSIS_TOPIC", "video-analysis-topic")
        self.group = os.getenv("ROCKETMQ_PRODUCER_GROUP", "video-analysis-producer")
        self.timeout = int(os.getenv("ROCKETMQ_SEND_TIMEOUT_MS", "3000")) / 1000
        if not self.nameservers or not self.topic or not self.group or self.timeout <= 0:
            raise ValueError("RocketMQ 配置不可用")

    @staticmethod
    def _read_exact(connection, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            part = connection.recv(size - len(data))
            if not part:
                raise RuntimeError("RocketMQ 连接提前关闭")
            data.extend(part)
        return bytes(data)

    def _request(self, address: str, code: int, fields: dict, body: bytes = b"") -> tuple[dict, bytes]:
        host, port = address.rsplit(":", 1)
        opaque = random.randrange(1, 2**31)
        header = json.dumps({
            "code": code, "language": "PYTHON", "version": 0, "opaque": opaque,
            "flag": 0, "extFields": fields,
        }, separators=(",", ":")).encode("utf-8")
        frame = struct.pack(">II", 4 + len(header) + len(body), len(header)) + header + body
        with socket.create_connection((host.strip("[]"), int(port)), timeout=self.timeout) as connection:
            connection.sendall(frame)
            size = struct.unpack(">I", self._read_exact(connection, 4))[0]
            if not 4 <= size <= 16 * 1024 * 1024:
                raise RuntimeError("RocketMQ 响应帧大小不合法")
            response = self._read_exact(connection, size)
        marker = struct.unpack(">I", response[:4])[0]
        header_size = marker & 0xFFFFFF
        if marker >> 24 != 0 or header_size > size - 4:
            raise RuntimeError("RocketMQ 响应头不合法")
        result = json.loads(response[4:4 + header_size])
        if result.get("opaque") != opaque or result.get("flag", 0) & 1 != 1:
            raise RuntimeError("RocketMQ 响应与请求不匹配")
        return result, response[4 + header_size:]

    def _route(self) -> tuple[dict, bool]:
        last_error = None
        for nameserver in self.nameservers:
            try:
                header, body = self._request(nameserver, 105, {
                    "topic": self.topic, "acceptStandardJsonOnly": "true",
                })
                default_route = header.get("code") == 17
                if default_route:
                    header, body = self._request(nameserver, 105, {
                        "topic": "TBW102", "acceptStandardJsonOnly": "true",
                    })
                if header.get("code") != 0:
                    raise RuntimeError(f"RocketMQ 路由查询失败 code={header.get('code')}")
                return json.loads(body), default_route
            except (OSError, ValueError, RuntimeError) as exc:
                last_error = exc
        raise RuntimeError("RocketMQ NameServer 不可用") from last_error

    def publish(self, message: dict) -> None:
        route, default_route = self._route()
        masters = {broker["brokerName"]: broker.get("brokerAddrs", {}).get("0")
                   for broker in route.get("brokerDatas", [])}
        queues = [queue for queue in route.get("queueDatas", [])
                  if queue.get("perm", 0) & 2 and queue.get("writeQueueNums", 0) > 0
                  and masters.get(queue["brokerName"])]
        if not queues:
            raise RuntimeError("RocketMQ 主题没有可写主节点")
        queue = random.choice(queues)
        count = min(queue["writeQueueNums"], 4) if default_route else queue["writeQueueNums"]
        fields = {
            "producerGroup": self.group, "topic": self.topic, "defaultTopic": "TBW102",
            "defaultTopicQueueNums": "4", "queueId": str(random.randrange(count)),
            "sysFlag": "0", "bornTimestamp": str(int(time.time() * 1000)), "flag": "0",
            "reconsumeTimes": "0", "unitMode": "false", "batch": "false",
            "properties": f"UNIQ_KEY\x01{uuid.uuid4().hex.upper()}\x02WAIT\x01true\x02contentType\x01application/json\x02",
        }
        header, _ = self._request(
            masters[queue["brokerName"]], 10, fields,
            json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        )
        if header.get("code") != 0:
            raise RuntimeError(f"RocketMQ 消息投递失败 code={header.get('code')}")


def get_analysis_publisher() -> Callable[[], RocketMQPublisher]:
    return RocketMQPublisher
