import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

SERVICE = "p14-graph-knowledge-builder"
tracer = trace.get_tracer(SERVICE, "1.0.0")
runs_finished = Counter("p14_ingestion_runs", "Terminal ingestion run states", ["status", "outcome"])
stage_seconds = Histogram(
    "p14_ingestion_stage_seconds",
    "Duration of each pipeline stage",
    ["stage"],
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
)
extraction_rejections = Counter("p14_extraction_rejections", "Model proposals rejected by the validator", ["reason"])


def configure_tracing():
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    trace.set_tracer_provider(provider)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return provider
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    return provider
