"""Optional OpenTelemetry instrumentation helper."""

from __future__ import annotations

import structlog
from fastapi import FastAPI

from app.core.config import settings

logger = structlog.get_logger(__name__)


def setup_telemetry(app: FastAPI) -> None:
    """Instrument FastAPI with OpenTelemetry when OTLP endpoint is configured."""
    if not settings.otel_exporter_otlp_endpoint:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider

        resource = Resource(attributes={"service.name": settings.otel_service_name})
        provider = TracerProvider(resource=resource)
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
        logger.info("otel_instrumented", endpoint=settings.otel_exporter_otlp_endpoint)
    except Exception as exc:
        logger.warning("otel_setup_skipped", error=str(exc))
