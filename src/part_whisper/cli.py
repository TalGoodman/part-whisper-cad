"""Starts PartWhisper: uv run --no-dev part-whisper"""

from __future__ import annotations

import argparse
import logging
import socket
import threading
import time
import urllib.request
import webbrowser

from part_whisper import __version__

HOST = "127.0.0.1"
FIRST_PORT = 8765


def free_port(wanted: int | None) -> int:
    """The wanted port, or the first free one of ten."""
    candidates = [wanted] if wanted is not None else list(range(FIRST_PORT, FIRST_PORT + 10))
    for port in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((HOST, port))
            except OSError:
                continue
            return port
    raise SystemExit(
        f"Port {candidates[0]} is already in use. Close the other program, "
        "or choose another one, for example: uv run --no-dev part-whisper --port 9000"
    )


def open_when_ready(address: str) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(f"{address}/api/health", timeout=1):  # noqa: S310
                webbrowser.open(address)
                return
        except OSError:
            time.sleep(0.25)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="part-whisper", description="Starts PartWhisper.")
    parser.add_argument("--port", type=int, help="use this port instead of the first free one")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--version", action="version", version=f"PartWhisper {__version__}")
    options = parser.parse_args(arguments)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    import uvicorn

    from part_whisper.server.app import create_app
    from part_whisper.server.real_backend import RealBackend

    port = free_port(options.port)
    address = f"http://{HOST}:{port}"
    print(f"PartWhisper {__version__} runs at {address}")
    print("The first start can take a minute. Press Ctrl+C to stop.")
    if not options.no_browser:
        threading.Thread(target=open_when_ready, args=(address,), daemon=True).start()
    uvicorn.run(create_app(RealBackend()), host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
