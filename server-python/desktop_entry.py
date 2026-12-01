"""Run the desktop API or its read-only environment checks."""

import argparse
import os
from pathlib import Path
import re
import sys
from threading import Thread

from dotenv import load_dotenv
import uvicorn


class DesktopServer(uvicorn.Server):
    def __init__(self, config, nonce):
        super().__init__(config)
        self.nonce = nonce

    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started and not self.should_exit and self.nonce:
            print(f"PIVIDEO_BACKEND_READY:{self.nonce}", flush=True)

    def stop_when_parent_closes_stdin(self):
        # The parent owns this pipe for the process's lifetime.
        try:
            while sys.stdin.buffer.read(4096):
                pass
        finally:
            self.should_exit = True


def valid_port(value):
    if re.fullmatch(r"[0-9]{1,5}", value) and 1 <= int(value) <= 65535:
        return int(value)
    raise argparse.ArgumentTypeError("port must be between 1 and 65535")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    serve.add_argument("--port", type=valid_port, default="8000")
    doctor = commands.add_parser("doctor")
    doctor.add_argument("--json", action="store_true")
    args = parser.parse_args(["serve"] if argv == [] else argv)

    nonce = os.environ.get("PIVIDEO_BACKEND_NONCE")
    env_file = os.environ.get("PIVIDEO_ENV_FILE")
    if env_file:
        config_path = Path(env_file)
        if not config_path.is_absolute() or not config_path.is_file():
            parser.error("PIVIDEO_ENV_FILE must be an absolute path to an existing file")
        load_dotenv(config_path, override=False)

    if args.command == "doctor":
        from app.doctor import main as run_doctor

        return run_doctor(["--json"] if args.json else [])

    if getattr(sys, "frozen", False):
        os.environ.setdefault("YTDLP_PATH", str(Path(sys.executable).with_name("yt-dlp.exe")))
    from app.main import app

    if nonce and not re.fullmatch(r"[0-9a-f]{32,128}", nonce, re.IGNORECASE):
        parser.error("PIVIDEO_BACKEND_NONCE must contain 32–128 hexadecimal characters")
    config = uvicorn.Config(
        app, host=args.host, port=args.port, loop="asyncio", http="h11",
        ws="none", lifespan="on", proxy_headers=False, access_log=False,
        timeout_graceful_shutdown=4,
    )
    server = DesktopServer(config, nonce)
    if nonce:
        Thread(target=server.stop_when_parent_closes_stdin, daemon=True).start()
    server.run()
    return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
