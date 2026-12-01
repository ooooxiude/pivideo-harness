import json
import struct
import threading
import zlib

import pytest


def encoded_message(message, offset=0, *, sysflag=0, v2=False, topic=b"video-analysis-topic"):
    body = json.dumps(message, ensure_ascii=False).encode()
    if sysflag & 1:
        body = zlib.compress(body)
    record = struct.pack(">iiiiqqiq", -626843477 if v2 else -626843481,
                         zlib.crc32(body) & 0x7fffffff, 0, 0, offset, 123, sysflag, 0)
    record += bytes(20 if sysflag & 16 else 8)
    record += struct.pack(">q", 0) + bytes(20 if sysflag & 32 else 8)
    record += struct.pack(">iqi", 0, 0, len(body)) + body
    record += struct.pack(">H" if v2 else ">B", len(topic)) + topic
    record += struct.pack(">H", 0)
    return struct.pack(">i", 4 + len(record)) + record


@pytest.fixture
def consumer(monkeypatch):
    from app.rocketmq_consumer import RocketMQConsumer

    monkeypatch.setenv("ROCKETMQ_ANALYSIS_GROUP", "consumer-test")
    client = RocketMQConsumer()
    client._route = lambda: ({
        "brokerDatas": [{"brokerName": "broker-a", "brokerAddrs": {"0": "localhost:10911"}}],
        "queueDatas": [{"brokerName": "broker-a", "readQueueNums": 1, "perm": 6}],
    }, False)
    client.requests = []
    client.committed = None
    client.pull_code = 0
    client.next_offset = 2
    client.messages = encoded_message({"mediaId": 1}, 0) + encoded_message({"mediaId": 2}, 1)

    def request(address, code, fields, body=b""):
        client.requests.append((address, code, fields, body))
        if code == 14:
            return ({"code": 22} if client.committed is None else
                    {"code": 0, "extFields": {"offset": str(client.committed)}}), b""
        if code in (30, 31):
            return {"code": 0, "extFields": {"offset": "0" if code == 31 else "2"}}, b""
        if code == 15:
            client.committed = int(fields["commitOffset"])
            return {"code": 0}, b""
        if code == 11:
            data = client.messages if int(fields["queueOffset"]) < 2 else b""
            return {"code": client.pull_code if data else 19,
                    "extFields": {"nextBeginOffset": str(client.next_offset)}}, data
        raise AssertionError(code)

    client._request = request
    return client


@pytest.mark.parametrize("sysflag,v2", [(0, False), (16, False), (32, False), (48, True), (1, False), (769, True)])
def test_decode_java_message_layout(sysflag, v2):
    from app.rocketmq_consumer import decode_messages

    message = {"mediaId": 8, "userGoal": "总结视频"}
    result = decode_messages(encoded_message(message, 7, sysflag=sysflag, v2=v2))
    assert [(item.queue_offset, item.message) for item in result] == [(7, message)]


@pytest.mark.parametrize("body", [b"bad", b"\x00\x00\x00\x80",
                                  encoded_message({})[:-1]])
def test_invalid_message_fails_closed(body):
    from app.rocketmq_consumer import decode_messages

    with pytest.raises(ValueError):
        decode_messages(body)


@pytest.mark.parametrize("kind", ["null", "list", "json", "utf8"])
def test_valid_framed_poison_is_delivered_before_later_message_and_committed(consumer, kind):
    poison = encoded_message(None if kind != "list" else ["secret-token-that-must-not-leak"], 0)
    if kind == "json":
        poison = poison.replace(b"null", b"bad!", 1)
    elif kind == "utf8":
        poison = poison.replace(b"null", b"\xff\xff\xff\xff", 1)
    consumer.messages = poison + encoded_message({"mediaId": 2}, 1)
    seen = []
    assert consumer.poll_once(seen.append) == 2
    assert seen == [{"invalidMessage": "RocketMQ body must be a JSON object"}, {"mediaId": 2}]
    assert consumer.committed == 2


def test_poison_handler_failure_leaves_poison_and_later_message_unacknowledged(consumer):
    consumer.messages = encoded_message(None, 0) + encoded_message({"mediaId": 2}, 1)
    def failed_ledger_or_dead_letter(message):
        assert "invalidMessage" in message
        raise RuntimeError("poison tracking unavailable")
    with pytest.raises(RuntimeError, match="poison tracking unavailable"):
        consumer.poll_once(failed_ledger_or_dead_letter)
    assert consumer.committed is None


def test_successful_callbacks_commit_each_message_and_survive_restart(consumer):
    seen = []
    assert consumer.poll_once(seen.append) == 2
    assert seen == [{"mediaId": 1}, {"mediaId": 2}]
    assert [r[2]["commitOffset"] for r in consumer.requests if r[1] == 15] == ["1", "2"]
    assert consumer.poll_once(seen.append) == 0
    assert len(seen) == 2
    pull = next(r[2] for r in consumer.requests if r[1] == 11)
    assert pull["consumerGroup"] == "consumer-test"
    assert pull["sysFlag"] == "4"
    assert pull["subscription"] == "*"
    assert pull["expressionType"] == "TAG"
    assert next(r[2] for r in consumer.requests if r[1] == 14)["setZeroIfNotFound"] == "false"


def test_callback_failure_does_not_commit_it_or_later_batch_messages(consumer):
    def handler(message):
        if message["mediaId"] == 2:
            raise RuntimeError("retry")

    with pytest.raises(RuntimeError, match="retry"):
        consumer.poll_once(handler)
    assert consumer.committed == 1
    # A restarted owner queries the durable broker offset rather than its own cache.
    consumer.messages = encoded_message({"mediaId": 2}, 1)
    seen = []
    consumer.poll_once(seen.append)
    assert seen == [{"mediaId": 2}]
    assert consumer.committed == 2


def test_missing_offset_starts_at_earliest_retained_message(consumer):
    original = consumer._request
    def request(address, code, fields, body=b""):
        if code == 31:
            return {"code": 0, "extFields": {"offset": "5"}}, b""
        return original(address, code, fields, body)
    consumer._request = request
    consumer.poll_once(lambda message: None)
    assert next(r[2] for r in consumer.requests if r[1] == 11)["queueOffset"] == "5"


@pytest.mark.parametrize("code", [1, 16, 17, 24])
def test_broker_pull_errors_do_not_commit(consumer, code):
    consumer.pull_code = code
    with pytest.raises(RuntimeError, match="RocketMQ"):
        consumer.poll_once(lambda message: None)
    assert consumer.committed is None


@pytest.mark.parametrize("code", [20, 21])
def test_no_message_offset_correction_is_persisted(consumer, code):
    consumer.pull_code = code
    consumer.messages = b""
    original = consumer._request
    def request(address, request_code, fields, body=b""):
        if request_code == 11:
            return {"code": code, "extFields": {"nextBeginOffset": "3"}}, b""
        return original(address, request_code, fields, body)
    consumer._request = request
    assert consumer.poll_once(lambda message: pytest.fail("no body")) == 0
    assert consumer.committed == 3


def test_stop_during_handler_leaves_message_for_next_owner(consumer):
    event = threading.Event()
    assert consumer.poll_once(lambda message: event.set(), event) == 0
    assert consumer.committed is None


def test_inspection_does_not_pull_or_modify_offsets(consumer):
    assert consumer.inspect_offsets() == [{"brokerName": "broker-a", "queueId": 0,
        "committedOffset": None, "minOffset": 0, "maxOffset": 2, "pending": 2}]
    assert not any(r[1] in (11, 15) for r in consumer.requests)


def test_no_default_topic_queues_are_consumed(consumer):
    route, _ = consumer._route()
    consumer._route = lambda: (route, True)
    assert consumer.poll_once(lambda message: pytest.fail("not this topic")) == 0
    assert consumer.requests == []


def test_run_retries_failure_and_observes_stop(consumer):
    event = threading.Event()
    calls = []
    def handler(message):
        calls.append(message)
        if len(calls) == 1:
            raise RuntimeError("temporary")
        event.set()
    consumer.poll_interval = 0.001
    consumer.run(handler, event)
    assert len(calls) == 2
    assert consumer.committed is None


def test_commit_failure_retries_message_instead_of_advancing_local_cursor(consumer):
    original = consumer._request
    failed = False
    def request(address, code, fields, body=b""):
        nonlocal failed
        if code == 15 and not failed:
            failed = True
            return {"code": 1}, b""
        return original(address, code, fields, body)
    consumer._request = request
    seen = []
    with pytest.raises(RuntimeError, match="RocketMQ"):
        consumer.poll_once(seen.append)
    assert consumer.committed is None
    consumer.poll_once(seen.append)
    assert seen == [{"mediaId": 1}, {"mediaId": 1}, {"mediaId": 2}]
    assert consumer.committed == 2


@pytest.mark.parametrize("mutation", ["topic", "queue", "offset", "compression", "truncated"])
def test_malformed_batch_is_never_partially_acknowledged(consumer, mutation):
    first = encoded_message({"mediaId": 1}, 0)
    second = encoded_message({"mediaId": 2}, 1)
    if mutation == "topic":
        second = encoded_message({"mediaId": 2}, 1, topic=b"other-topic")
    elif mutation == "queue":
        second = second[:12] + struct.pack(">i", 1) + second[16:]
    elif mutation == "offset":
        second = encoded_message({"mediaId": 2}, 0)
    elif mutation == "compression":
        second = second[:36] + struct.pack(">i", 257) + second[40:]
    else:
        second = second[:-1]
    consumer.messages = first + second
    with pytest.raises(ValueError):
        consumer.poll_once(lambda message: pytest.fail("decode entire batch before callback"))
    assert consumer.committed is None


def test_consumer_group_uses_spring_compatible_environment(monkeypatch):
    from app.rocketmq_consumer import RocketMQConsumer

    monkeypatch.delenv("ROCKETMQ_ANALYSIS_GROUP", raising=False)
    monkeypatch.delenv("ROCKETMQ_CONSUMER_GROUP", raising=False)
    assert RocketMQConsumer().group == "video-analysis-consumer"
    monkeypatch.setenv("ROCKETMQ_CONSUMER_GROUP", "alias")
    assert RocketMQConsumer().group == "alias"
    monkeypatch.setenv("ROCKETMQ_ANALYSIS_GROUP", "spring")
    assert RocketMQConsumer().group == "spring"
