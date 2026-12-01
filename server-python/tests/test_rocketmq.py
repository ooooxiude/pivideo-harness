import json
import socketserver
import struct
import threading

import pytest


def read_exact(stream, size):
    result = b""
    while len(result) < size:
        part = stream.read(size - len(result))
        if not part:
            raise EOFError()
        result += part
    return result


@pytest.fixture
def remoting_servers(monkeypatch):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            size = struct.unpack(">I", read_exact(self.rfile, 4))[0]
            frame = read_exact(self.rfile, size)
            header_size = struct.unpack(">I", frame[:4])[0]
            assert header_size >> 24 == 0
            header = json.loads(frame[4:4 + header_size])
            body = frame[4 + header_size:]
            self.server.requests.append((header, body))
            code, response_body = self.server.answer(header, body)
            response = json.dumps({"code": code, "opaque": header["opaque"], "flag": 1,
                                   "extFields": {"msgId": "test-id", "queueId": "0", "queueOffset": "1"}}).encode()
            payload = struct.pack(">I", len(response)) + response + response_body
            self.wfile.write(struct.pack(">I", len(payload)) + payload)

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    broker = Server(("127.0.0.1", 0), Handler)
    nameserver = Server(("127.0.0.1", 0), Handler)
    broker.requests = []
    nameserver.requests = []
    broker.answer = lambda header, body: (0, b"")
    route = {
        "brokerDatas": [{"brokerName": "broker-a", "brokerAddrs": {"0": f"127.0.0.1:{broker.server_address[1]}"}}],
        "queueDatas": [{"brokerName": "broker-a", "writeQueueNums": 4, "perm": 6}],
    }
    nameserver.answer = lambda header, body: (0, json.dumps(route).encode())
    threads = [threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
               for server in (broker, nameserver)]
    for thread in threads:
        thread.start()
    monkeypatch.setenv("ROCKETMQ_NAME_SERVER", f"127.0.0.1:{nameserver.server_address[1]}")
    monkeypatch.setenv("ROCKETMQ_ANALYSIS_TOPIC", "video-analysis-topic")
    monkeypatch.setenv("ROCKETMQ_PRODUCER_GROUP", "video-analysis-producer")
    monkeypatch.setenv("ROCKETMQ_SEND_TIMEOUT_MS", "3000")
    try:
        yield broker, nameserver, route
    finally:
        for server in (broker, nameserver):
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join()


def test_publisher_sends_java_compatible_json_over_rocketmq_remoting(remoting_servers):
    from app.rocketmq import RocketMQPublisher

    broker, nameserver, _ = remoting_servers
    message = {"mediaId": 8, "action": "START_ANALYSIS", "contentHash": "media-8",
               "userGoal": "总结视频", "mode": "GENERAL"}

    RocketMQPublisher().publish(message)

    assert nameserver.requests[0][0]["code"] == 105
    assert nameserver.requests[0][0]["extFields"]["topic"] == "video-analysis-topic"
    header, body = broker.requests[0]
    assert header["code"] == 10
    assert header["flag"] == 0
    assert header["extFields"]["producerGroup"] == "video-analysis-producer"
    assert header["extFields"]["topic"] == "video-analysis-topic"
    assert header["extFields"]["queueId"] in ("0", "1", "2", "3")
    assert "UNIQ_KEY\x01" in header["extFields"]["properties"]
    assert json.loads(body) == message


def test_publisher_uses_default_route_for_new_topic(remoting_servers):
    from app.rocketmq import RocketMQPublisher

    broker, nameserver, route = remoting_servers
    nameserver.answer = lambda header, body: (
        (17, b"") if header["extFields"]["topic"] != "TBW102" else (0, json.dumps(route).encode())
    )

    RocketMQPublisher().publish({"mediaId": 8})

    assert [item[0]["extFields"]["topic"] for item in nameserver.requests] == ["video-analysis-topic", "TBW102"]
    assert broker.requests[0][0]["extFields"]["topic"] == "video-analysis-topic"


def test_publisher_does_not_report_broker_rejection_as_success_or_retry_send(remoting_servers):
    from app.rocketmq import RocketMQPublisher

    broker, _, _ = remoting_servers
    broker.answer = lambda header, body: (1, b"")

    with pytest.raises(RuntimeError, match="RocketMQ"):
        RocketMQPublisher().publish({"mediaId": 8})

    assert len(broker.requests) == 1
