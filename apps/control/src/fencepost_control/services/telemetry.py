"""Optional OpenTelemetry tracing.

Instrumentation is opt-in and off by default: with ``FENCEPOST_OTEL_ENDPOINT``
empty, :func:`setup_tracing` returns immediately and nothing from the
OpenTelemetry packages is imported, so a deployment that does not want traces
pays nothing for the capability — including not needing the packages
installed (they live in the optional ``otel`` extra).

When an endpoint is set, FastAPI and httpx are auto-instrumented and spans go
to it over OTLP/HTTP. :func:`span` is the manual helper for the few places
worth seeing in a trace on their own (ClickHouse queries, policy compilation);
it is a no-op context manager when tracing is off, so call sites read the same
either way.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from typing import Any

log = logging.getLogger("fencepost.telemetry")

#: Set by setup_tracing when instrumentation is live.
_tracer: Any | None = None


def tracing_enabled() -> bool:
    return _tracer is not None


def setup_tracing(app: Any, settings: Any) -> bool:
    """Wire OTLP tracing when configured. Returns whether it was enabled.

    Failure to set tracing up is logged and swallowed: observability must
    never be the reason the control plane refuses to boot.
    """
    global _tracer

    endpoint = (getattr(settings, "otel_endpoint", "") or "").strip()
    if not endpoint:
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import ParentBasedTraceIdRatio
    except ImportError:
        log.warning(
            "FENCEPOST_OTEL_ENDPOINT is set but the OpenTelemetry packages are "
            "missing; install the 'otel' extra. Continuing without tracing."
        )
        return False

    try:
        ratio = float(getattr(settings, "otel_sample_ratio", 1.0) or 1.0)
        provider = TracerProvider(
            resource=Resource.create(
                {
                    "service.name": "fencepost-control",
                    "service.version": _version(),
                    "deployment.environment": getattr(settings, "environment", "dev"),
                }
            ),
            sampler=ParentBasedTraceIdRatio(ratio),
        )
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces"))
        )
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
        with contextlib.suppress(ImportError):
            from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

            HTTPXClientInstrumentor().instrument()

        _tracer = trace.get_tracer("fencepost.control")
        log.info("tracing enabled, exporting to %s (sample ratio %.2f)", endpoint, ratio)
        return True
    except Exception:
        log.exception("tracing setup failed; continuing without it")
        return False


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("fencepost-control")
    except PackageNotFoundError:
        return "0.0.0"


@contextlib.contextmanager
def span(name: str, **attributes: Any) -> Iterator[None]:
    """Record a span when tracing is on; otherwise do nothing at all."""
    if _tracer is None:
        yield
        return
    with _tracer.start_as_current_span(name) as current:
        for key, value in attributes.items():
            if value is not None:
                current.set_attribute(key, value)
        yield


def reset_for_tests() -> None:
    """Drop the tracer so tests can exercise both states."""
    global _tracer
    _tracer = None
