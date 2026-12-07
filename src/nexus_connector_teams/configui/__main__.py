"""Serves the setup page: `uv run python -m nexus_connector_teams.configui [--addr localhost:8090]`."""

from __future__ import annotations

import argparse
import logging
import sys

from ..settings import os_env
from .connector import PAGE_TITLE, programs
from .server import Server, loopback, serve


def split_addr(addr: str) -> tuple[str, int]:
    """addr's host and port, as host:port or [ipv6]:port. Raises ValueError."""
    host, sep, port = addr.rpartition(":")
    if not sep or not port.isdigit():
        raise ValueError(f"{addr!r} isn't host:port")
    return host.strip("[]"), int(port)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m nexus_connector_teams.configui", description=__doc__)
    parser.add_argument("--addr", default="localhost:8090", help="address to listen on; keep it on localhost")
    args = parser.parse_args(argv)
    try:
        host, port = split_addr(args.addr)
    except ValueError as e:
        sys.exit(f"--addr: {e}")
    if not loopback(host):
        sys.exit(f"--addr must be on localhost, not {host!r}: the page handles credentials")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger(__name__).info("Open http://%s", args.addr)
    try:
        serve(Server(os_env(), programs(), PAGE_TITLE), host, port)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
