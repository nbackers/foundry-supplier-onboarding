"""Tracing that is safe by default.

If `opentelemetry` is installed and `APPLICATIONINSIGHTS_CONNECTION_STRING` is set, spans go to Application Insights
through the Azure Monitor distro; otherwise `span` is a no-op. Span attributes pass through `guards.safe_event`, so
documents, prompts and model output are never attached to a trace, whatever a caller passes.

Foundry also traces agent runs on the service side; connect the project to the same Application Insights resource
to see both in one place.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from .guards import safe_event

_tracer = None


def configure() -> bool:
    """Turn on export to Application Insights. Returns False if the optional packages or settings are missing."""
    global _tracer
    if not os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        return False
    try:
        from azure.identity import DefaultAzureCredential  # noqa: PLC0415
        from azure.monitor.opentelemetry import configure_azure_monitor  # noqa: PLC0415
        from opentelemetry import trace  # noqa: PLC0415
    except ImportError:
        return False
    # Application Insights has local auth disabled, so telemetry is sent with an Entra identity.
    configure_azure_monitor(credential=DefaultAzureCredential())
    _tracer = trace.get_tracer("contoso.onboarding")
    return True


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[None]:
    if _tracer is None:
        yield
        return
    with _tracer.start_as_current_span(name) as s:
        for key, value in safe_event(attributes).items():
            s.set_attribute(f"onboarding.{key}", value if isinstance(value, (str, int, float, bool)) else str(value))
        yield
