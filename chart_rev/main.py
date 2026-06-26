from __future__ import annotations

import socket
import sys

import uvicorn

from chart_rev.config import config


def _already_listening(host: str, port: int) -> bool:
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((probe_host, port)) == 0


def main() -> None:
    host, port = config.bot.http_host, config.bot.http_port
    if _already_listening(host, port):
        url = f"http://localhost:{port}"
        print(
            f"\nChartReviwer is ALREADY RUNNING on :{port}.\n"
            f"  Dashboard : {url}\n",
            file=sys.stderr,
        )
        return
    uvicorn.run(
        "chart_rev.api.app:app",
        host=host,
        port=port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
