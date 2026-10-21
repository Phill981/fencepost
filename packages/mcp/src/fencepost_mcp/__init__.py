"""Fencepost MCP server: let AI assistants query bot traffic and manage Fencepost policies."""

import argparse
import logging

__version__ = "0.1.0"


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="fencepost-mcp",
        description="Fencepost MCP server (configure with FENCEPOST_* env vars; see README).",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="host for streamable-http")
    parser.add_argument("--port", type=int, default=8765, help="port for streamable-http")
    args = parser.parse_args()

    from fencepost_mcp.server import build_server

    # httpx logs every request at INFO; keep stderr quiet (stdout is the MCP channel).
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        server = build_server()
    except ValueError as exc:
        parser.exit(2, f"fencepost-mcp: {exc}\n")
    if args.transport == "stdio":
        server.run("stdio")
    else:
        server.run("streamable-http", host=args.host, port=args.port)
