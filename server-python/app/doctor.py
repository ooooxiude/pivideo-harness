"""Read-only backend readiness checks; no uploads, messages or paid model calls.

Run from server-python: python -m app.doctor [--json]. Exit 1 means a required
check failed. Optional Pi checks produce warnings and never gate the backend.
"""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from dotenv import load_dotenv

from .bootstrap import validate_schema
from .database import connect_mysql
from .rocketmq import RocketMQPublisher


class ReadinessError(RuntimeError):
    """Only fixed, non-sensitive messages may be placed in this exception."""


def check_mysql():
    connection = connect_mysql()
    try:
        validate_schema(connection)
    finally:
        connection.close()
    return "Required tables and columns readable"


def check_redis():
    from .session import RedisSessionStore

    store = RedisSessionStore()
    try:
        if store.client.ping() is not True:
            raise ReadinessError("Redis PING failed")
    finally:
        store.close()
    return "PING succeeded"


def check_minio():
    from minio import Minio
    import urllib3

    endpoint = urlsplit(os.getenv("MINIO_ENDPOINT", "http://localhost:9000"))
    if endpoint.scheme not in ("http", "https") or not endpoint.hostname:
        raise ReadinessError("Invalid MinIO endpoint configuration")
    # Use bounded network timeouts: the normal client may wait several minutes.
    client = Minio(endpoint.netloc, access_key=os.environ["MINIO_ACCESS_KEY"],
                   secret_key=os.environ["MINIO_SECRET_KEY"], secure=endpoint.scheme == "https",
                   http_client=urllib3.PoolManager(timeout=urllib3.Timeout(connect=3, read=3), retries=False))
    if not client.bucket_exists(os.getenv("MINIO_BUCKET", "media")):
        raise ReadinessError("Configured MinIO bucket is missing; create it before uploads")
    return "Configured bucket accessible"


def check_qdrant():
    if os.getenv("QDRANT_ENABLED", "true").lower() != "true":
        return "Disabled by configuration"
    url = os.getenv("QDRANT_URL", "http://localhost:6333").rstrip("/")
    headers = {}
    if os.getenv("QDRANT_API_KEY"):
        headers["api-key"] = os.environ["QDRANT_API_KEY"]
    with urlopen(Request(url + "/collections", headers=headers), timeout=3) as response:
        data = json.load(response)
    if not isinstance(data, dict) or data.get("status") != "ok":
        raise ReadinessError("Qdrant collections query failed")
    return "Authenticated collections query succeeded"


def check_rocketmq():
    publisher = RocketMQPublisher()
    route, _ = publisher._route()
    addresses = {item.get("brokerAddrs", {}).get("0") for item in route.get("brokerDatas", [])}
    addresses.discard(None)
    if not addresses:
        raise ReadinessError("RocketMQ route has no master broker")
    for address in addresses:
        host, port = address.rsplit(":", 1)
        with socket.create_connection((host.strip("[]"), int(port)), timeout=3):
            pass
    return "NameServer route and advertised broker TCP reachable"


def _run_tool(arguments):
    result = subprocess.run(arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                            timeout=10, check=False,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if result.returncode:
        raise ReadinessError("Local executable returned a failure status")
    return result.stdout + "\n" + result.stderr


def check_ffmpeg():
    directory = os.getenv("FFMPEG_DIR", "")
    command = str(Path(directory) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")) if directory else "ffmpeg"
    try:
        output = _run_tool([command, "-version"])
    except OSError:
        raise ReadinessError("FFmpeg cannot be launched; install it or configure FFMPEG_DIR") from None
    except subprocess.TimeoutExpired:
        raise ReadinessError("FFmpeg version probe timed out") from None
    if "ffmpeg version" not in output.lower():
        raise ReadinessError("FFmpeg executable did not return version information")
    return "FFmpeg executable available"


def check_tesseract():
    try:
        output = _run_tool([os.getenv("OCR_COMMAND", "tesseract"), "--list-langs"])
    except OSError:
        raise ReadinessError("Tesseract cannot be launched; install it or configure OCR_COMMAND") from None
    except subprocess.TimeoutExpired:
        raise ReadinessError("Tesseract language probe timed out") from None
    languages = {line.strip() for line in output.splitlines()}
    if not {"chi_sim", "eng"} <= languages:
        raise ReadinessError("Tesseract requires installed chi_sim and eng language data")
    return "Tesseract chi_sim and eng language data available"


def check_model_config():
    if not os.getenv("SILICONFLOW_API_KEY", "").strip():
        raise ReadinessError("SILICONFLOW_API_KEY is missing; analysis, ASR and embeddings need it")
    return "Model API key configured; credentials and paid model calls not tested"


def check_pi():
    if not os.getenv("PI_SERVICE_TOKEN", "") and not os.getenv("PI_AGENT_URL", ""):
        return "Optional Pi Agent is not configured"
    from .pi_agent import PiAgentClient

    client = PiAgentClient()
    if len(client.token.encode("utf-8")) < 16:
        raise ReadinessError("Optional Pi Agent needs a service token of at least 16 UTF-8 bytes")
    parsed = urlsplit(client.base_url)
    with socket.create_connection((parsed.hostname, parsed.port or 80), timeout=3):
        pass
    return "Optional Pi Agent configuration valid and TCP reachable"


def configured_checks():
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    return [("mysql", check_mysql, True), ("redis", check_redis, True),
            ("minio", check_minio, True), ("qdrant", check_qdrant, True),
            ("rocketmq", check_rocketmq, True), ("ffmpeg", check_ffmpeg, True),
            ("tesseract", check_tesseract, True), ("model_config", check_model_config, True),
            ("pi", check_pi, False)]


def run_checks(checks):
    results = []
    for name, check, required in checks:
        try:
            detail = check()
            status = "pass"
        except ReadinessError as error:
            detail = str(error)
            status = "fail" if required else "warning"
        except Exception:
            # Connector exceptions can contain credentials, hostnames, signed
            # URLs, full commands or server response bodies. Never display them.
            detail = "Check failed; inspect configuration, access and service availability"
            status = "fail" if required else "warning"
        results.append({"check": name, "status": status, "detail": detail})
    return results


def render_results(results, as_json=False):
    if as_json:
        print(json.dumps({"ready": not any(item["status"] == "fail" for item in results),
                          "checks": results}, ensure_ascii=True))
    else:
        for item in results:
            print(f"[{item['status'].upper()}] {item['check']}: {item['detail']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit sanitized JSON")
    args = parser.parse_args(argv)
    results = run_checks(configured_checks())
    render_results(results, as_json=args.json)
    return int(any(item["status"] == "fail" for item in results))


if __name__ == "__main__":
    raise SystemExit(main())
