import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError

import pytest

from app.analysis_submit import AnalysisSubmitError


SECRET = "test-pi-service-token-1234567890"
# Generated with Java 21 Mac(HmacSHA256) and Base64.getUrlEncoder().withoutPadding().
JAVA_TICKET = "Nzo4OjE3MDAwMDAxODA.g_8-jfrDTmthyAKyjeDv1G_mefXV00gLYqiyjHJUzHg"


@pytest.fixture
def capability(monkeypatch):
    from app.pi_agent import PiCapabilityService

    monkeypatch.setenv("PI_SERVICE_TOKEN", SECRET)
    monkeypatch.setenv("AGENT_MAX_DURATION_MS", "120000")
    monkeypatch.setattr("app.pi_agent.time.time", lambda: 1700000000)
    return PiCapabilityService()


def test_capability_matches_independently_generated_java_vector(capability):
    assert capability.issue(7, 8) == JAVA_TICKET
    assert capability.verify(JAVA_TICKET, 7, 8)
    assert not capability.verify(JAVA_TICKET, 7, 9)
    assert not capability.verify(JAVA_TICKET, 9, 8)


@pytest.mark.parametrize("now,valid", [(1699999999, False), (1700000000, True), (1700000180, True), (1700000181, False)])
def test_capability_enforces_java_expiry_window(capability, monkeypatch, now, valid):
    monkeypatch.setattr("app.pi_agent.time.time", lambda: now)
    assert capability.verify(JAVA_TICKET, 7, 8) == valid


@pytest.mark.parametrize("ticket", ["invalid", "a.b.c", "a" * 201 + ".a", "a." + "b" * 101,
                                    JAVA_TICKET[:-1] + "A", "!.!", "a.a", "", "."])
def test_capability_rejects_malformed_or_tampered_ticket(capability, ticket):
    assert not capability.verify(ticket, 7, 8)


def test_capability_requires_sufficient_utf8_secret_to_issue(monkeypatch):
    from app.pi_agent import PiCapabilityService

    monkeypatch.setenv("PI_SERVICE_TOKEN", "short")
    with pytest.raises(RuntimeError):
        PiCapabilityService().issue(7, 8)
    monkeypatch.setenv("PI_SERVICE_TOKEN", "密钥测试令牌至少十六字节")
    service = PiCapabilityService()
    assert service.verify(service.issue(7, 8), 7, 8)


def test_capability_covers_full_long_agent_run(capability, monkeypatch):
    monkeypatch.setenv("AGENT_MAX_DURATION_MS", "300000")
    ticket = capability.issue(7, 8)
    monkeypatch.setattr("app.pi_agent.time.time", lambda: 1700000359)
    assert capability.verify(ticket, 7, 8)
    monkeypatch.setattr("app.pi_agent.time.time", lambda: 1700000361)
    assert not capability.verify(ticket, 7, 8)


@pytest.fixture
def pi_http(monkeypatch):
    from app.pi_agent import PiAgentClient

    monkeypatch.setenv("PI_AGENT_URL", "http://127.0.0.1:3100/prefix/")
    monkeypatch.setenv("PI_SERVICE_TOKEN", SECRET)
    calls, responses = [], []

    def request(req, timeout):
        calls.append((req, timeout))
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(response if isinstance(response, bytes) else json.dumps(response).encode())

    monkeypatch.setattr("app.pi_agent.open_pi_request", request)
    return PiAgentClient(), calls, responses


def test_pi_client_preserves_payload_fields_local_prefix_and_response(pi_http):
    client, calls, responses = pi_http
    result = {"success": True, "answer": "回答", "provider": "pi", "toolCalls": 1, "extra": {"ok": True}}
    responses.append(result)
    assert client.video_search("  问题  ", 8, "capability", 7) == result
    req, timeout = calls[0]
    assert req.full_url == "http://127.0.0.1:3100/prefix/agent/video-search" and timeout == 120
    assert req.get_header("X-agent-service-token") == SECRET and req.get_header("Authorization") is None
    assert json.loads(req.data) == {"prompt": "  问题  ", "mediaId": 8, "capability": "capability", "userId": 7}


def test_pi_chat_sends_only_prompt(pi_http):
    client, calls, responses = pi_http
    responses.append({"success": True, "answer": ""})
    assert client.chat("prompt") == {"success": True, "answer": ""}
    assert json.loads(calls[0][0].data) == {"prompt": "prompt"}


def test_pi_budget_error_ends_task_instead_of_restarting_it(pi_http):
    from app.agent_budget import BudgetExceeded
    client, _, responses = pi_http
    responses.append(HTTPError(client.base_url, 504, "timeout", {}, io.BytesIO(
        b'{"errorCode":"ANALYSIS_BUDGET_EXCEEDED"}')))
    with pytest.raises(BudgetExceeded):
        client.analyze("goal", 8, 7, "ticket", "GENERAL", None)


def test_pi_schema_failure_is_terminal_and_retains_safe_diagnostic(pi_http):
    from app.analysis_worker import _permanent
    client, _, responses = pi_http
    responses.append(HTTPError(client.base_url, 422, "invalid", {}, io.BytesIO(
        b'{"errorCode":"INVALID_STRUCTURED_OUTPUT","error":"Executor omitted required mode sections"}')))
    with pytest.raises(AnalysisSubmitError) as caught:
        client.analyze("goal", 8, 7, "ticket", "GENERAL", None)
    assert _permanent(caught.value)
    assert "Executor omitted required mode sections" in str(caught.value)


def test_pi_analysis_client_sends_scoped_run_and_structured_response(pi_http):
    client, calls, responses = pi_http
    artifact = {"success": True, "plan": {"understoodGoal": "总结", "tasks": ["核验"]},
                "result": {"title": "总结", "conclusions": ["结论"], "evidence": [1]},
                "critique": {"passed": False}, "round": 2, "toolCalls": 3}
    responses.append(artifact)
    assert client.analyze("总结", 8, 7, "capability", "GENERAL", None) == artifact
    req, timeout = calls[0]
    assert req.full_url == "http://127.0.0.1:3100/prefix/agent/analyze"
    assert json.loads(req.data) == {"goal": "总结", "mediaId": 8, "userId": 7,
                                   "capability": "capability", "mode": "GENERAL", "maxRounds": 2}
    assert timeout > 0


def test_pi_analysis_client_rejects_missing_artifact(pi_http):
    client, _, responses = pi_http
    responses.append({"success": True, "answer": "looks good"})
    with pytest.raises(AnalysisSubmitError):
        client.analyze("总结", 8, 7, "capability", "GENERAL", None)


@pytest.mark.parametrize("response,message", [
    ({"success": False, "answer": "text"}, "Invalid Pi Agent response"),
    ({"success": True, "answer": None}, "Invalid Pi Agent response"),
    ([], "Invalid Pi Agent response"),
    (b"bad-json", "Pi Agent request failed"),
    (HTTPError("http://local", 500, "failed", {}, io.BytesIO()), "Pi Agent returned HTTP 500"),
    (URLError("unavailable"), "Pi Agent request failed"),
])
def test_pi_client_maps_bad_upstream_responses_to_502_without_retry(pi_http, response, message):
    client, calls, responses = pi_http
    responses.append(response)
    with pytest.raises(AnalysisSubmitError) as raised:
        client.chat("prompt")
    assert raised.value.status_code == 502 and str(raised.value) == message and len(calls) == 1


def test_pi_client_missing_token_returns_503_without_http(pi_http, monkeypatch):
    from app.pi_agent import PiAgentClient

    _, calls, _ = pi_http
    monkeypatch.setenv("PI_SERVICE_TOKEN", " ")
    with pytest.raises(AnalysisSubmitError) as raised:
        PiAgentClient().chat("prompt")
    assert raised.value.status_code == 503 and calls == []


@pytest.mark.parametrize("url", ["https://127.0.0.1:3100", "http://example.test:3100", "http://127.0.0.1.example.test",
                                 "http://user:password@127.0.0.1:3100", "http://127.0.0.1:3100?token=secret"])
def test_pi_client_rejects_nonlocal_or_credentialed_configuration(monkeypatch, url):
    from app.pi_agent import PiAgentClient

    monkeypatch.setenv("PI_AGENT_URL", url)
    with pytest.raises(ValueError):
        PiAgentClient()


def test_real_local_http_redirect_is_not_followed(monkeypatch):
    from app.pi_agent import PiAgentClient

    paths = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            paths.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(302)
            self.send_header("Location", "/redirected")
            self.end_headers()

        def do_GET(self):
            paths.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("PI_AGENT_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("PI_SERVICE_TOKEN", SECRET)
    try:
        with pytest.raises(AnalysisSubmitError) as raised:
            PiAgentClient().chat("test")
        assert raised.value.status_code == 502 and "302" in str(raised.value)
        assert paths == ["/agent/chat"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
