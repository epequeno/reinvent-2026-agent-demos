"""Attach the OpenAI instrumentor to the ADOT provider the distro installs.

The distro must load before this module (``opentelemetry-instrument uvicorn ...``). It registers
the global provider; creating another one here would orphan the spans.
"""


import contextvars

SESSION_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "omni_session_id", default=None
)


def _session_processor():
    try:
        from opentelemetry.sdk.trace import SpanProcessor
    except ImportError:
        return None

    class SessionSpanProcessor(SpanProcessor):
        def on_start(self, span, parent_context=None) -> None:
            session_id = SESSION_ID.get()
            if session_id:
                span.set_attribute("session.id", session_id)

        def on_end(self, span) -> None:
            pass

    return SessionSpanProcessor()


def instrument() -> None:
    import os

    if os.environ.get("INSTRUMENT_OPENAI") != "0":
        try:
            from openinference.instrumentation.openai import OpenAIInstrumentor

            OpenAIInstrumentor().instrument()
        except Exception:  # instrumentation is optional for local runs
            pass

    try:
        from opentelemetry import trace

        processor = _session_processor()
        provider = trace.get_tracer_provider()
        if processor is not None and hasattr(provider, "add_span_processor"):
            provider.add_span_processor(processor)
    except Exception:
        pass
