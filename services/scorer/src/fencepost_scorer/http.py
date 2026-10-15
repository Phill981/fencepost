"""A minimal health and metrics endpoint.

The scorer is a background consumer, not a web service, so it does not pull in
a web framework for two routes. This is a plain asyncio HTTP/1.1 responder
that answers ``GET /healthz`` and ``GET /metrics`` (Prometheus exposition
text) and closes the connection after each response.

It never affects consumption: it runs as its own task, and any error while
serving a request is swallowed.
"""

from __future__ import annotations

import asyncio
import logging

log = logging.getLogger("scorer.http")


def render_metrics(consumed: int, inserted: int, malformed: int,
                   rep_keys: int, spilled: int, dropped: int,
                   rep_failures: int = 0) -> str:
    """Render the scorer counters as Prometheus exposition text."""
    metrics = [
        ("fencepost_scorer_consumed_total", "counter",
         "Event messages consumed from the topic.", consumed),
        ("fencepost_scorer_inserted_total", "counter",
         "Event rows inserted into ClickHouse.", inserted),
        ("fencepost_scorer_malformed_total", "counter",
         "Messages skipped because they could not be parsed.", malformed),
        ("fencepost_scorer_reputation_keys_total", "counter",
         "Shared-reputation keys written to Redis.", rep_keys),
        ("fencepost_scorer_spilled_total", "counter",
         "Rows held in the in-memory spill after a failed insert.", spilled),
        ("fencepost_scorer_dropped_total", "counter",
         "Rows dropped because the spill was full.", dropped),
        ("fencepost_scorer_reputation_publish_failures_total", "counter",
         "Reputation publishes that failed (retried on the next flush).", rep_failures),
    ]
    lines: list[str] = []
    for name, kind, help_text, value in metrics:
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} {kind}")
        lines.append(f"{name} {value}")
    return "\n".join(lines) + "\n"


def _response(status: str, body: str, content_type: str) -> bytes:
    payload = body.encode()
    head = (
        f"HTTP/1.1 {status}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(payload)}\r\n"
        "Connection: close\r\n\r\n"
    )
    return head.encode() + payload


async def serve(consumer, sink, reputation, host: str = "0.0.0.0", port: int = 9100):
    """Start the endpoint; returns the asyncio server (close it on shutdown)."""

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = await asyncio.wait_for(reader.readline(), timeout=5)
            path = request.decode(errors="replace").split(" ")[1] if b" " in request else "/"
            if path.startswith("/healthz"):
                writer.write(_response("200 OK", '{"ok":true}', "application/json"))
            elif path.startswith("/metrics"):
                body = render_metrics(
                    consumed=consumer.meter.consumed,
                    inserted=sink.inserted,
                    malformed=consumer.meter.malformed,
                    rep_keys=reputation.keys_written,
                    spilled=sink.spilled,
                    dropped=sink.dropped,
                    rep_failures=getattr(reputation, "publish_failures", 0),
                )
                writer.write(_response("200 OK", body, "text/plain; version=0.0.4"))
            else:
                writer.write(_response("404 Not Found", "not found\n", "text/plain"))
            await writer.drain()
        except Exception:  # pragma: no cover — serving must never break consumption
            log.debug("metrics request failed", exc_info=True)
        finally:
            writer.close()

    server = await asyncio.start_server(handle, host, port)
    log.info("health/metrics listening on %s:%d", host, port)
    return server
