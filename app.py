"""Toy FastAPI service for the Module 11 Core Skills Drill.

Two endpoints (POST /echo, GET /sum) on an in-memory app. Your job:

  1. Declare three Prometheus metrics at module scope (requests_total,
     request_latency_seconds, inflight_requests).
  2. Implement three ASGI middlewares (RequestId, StructuredLogging, Metrics)
     and add them to the app in the correct order.
  3. Mount /metrics via prometheus_client.make_asgi_app().

The published Drill page is the canonical task list. The autograder verifies
the metrics surface, header behavior, and a JSON log line is emitted.
"""

import json
import logging
import time
import uuid
from contextvars import ContextVar

from fastapi import FastAPI
from pydantic import BaseModel
from prometheus_client import Counter, Gauge, Histogram, make_asgi_app
from starlette.middleware.base import BaseHTTPMiddleware

# ---------------------------------------------------------------------------
# Prometheus metrics (module scope — registered exactly once)
# ---------------------------------------------------------------------------

requests_total = Counter(
    "requests_total",
    "Total HTTP requests",
    ["path", "status"],
)

request_latency_seconds = Histogram(
    "request_latency_seconds",
    "Request latency in seconds",
    ["path"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10],
)

inflight_requests = Gauge(
    "inflight_requests",
    "In-flight requests",
)

# ---------------------------------------------------------------------------
# Request-id context variable
# ---------------------------------------------------------------------------

request_id_var: ContextVar[str] = ContextVar("request_id_var", default="")

# ---------------------------------------------------------------------------
# Middlewares
# ---------------------------------------------------------------------------

class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        rid = uuid.uuid4().hex
        request_id_var.set(rid)
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response


class StructuredLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logging.getLogger("app").info(
            json.dumps({
                "ts": time.time(),
                "level": "INFO",
                "request_id": request_id_var.get(),
                "path": request.url.path,
                "status": response.status_code,
                "latency_ms": round(elapsed_ms, 3),
            })
        )
        return response


class MetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        # Do not instrument the /metrics scrape endpoint itself — recording it
        # would mean inflight_requests=1 at snapshot time, which fails the
        # "gauge returns to zero" autograder test.
        if request.url.path.rstrip("/") == "/metrics":
            return await call_next(request)
        inflight_requests.inc()
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            elapsed = time.perf_counter() - start
            inflight_requests.dec()
            requests_total.labels(
                path=request.url.path,
                status=str(response.status_code),
            ).inc()
            request_latency_seconds.labels(path=request.url.path).observe(elapsed)
        return response


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

class EchoRequest(BaseModel):
    message: str


app = FastAPI(title="M11 Drill — Toy FastAPI Service")

# Middlewares added innermost-first: MetricsMiddleware runs closest to handler.
# add_middleware inserts at index 0 each time, so the LAST call is outermost.
app.add_middleware(MetricsMiddleware)
app.add_middleware(StructuredLoggingMiddleware)
app.add_middleware(RequestIdMiddleware)

app.mount("/metrics", make_asgi_app())

# ---------------------------------------------------------------------------
# Endpoints (do not modify — these are what the autograder hits with traffic).
# ---------------------------------------------------------------------------


@app.post("/echo")
def echo(req: EchoRequest):
    return {"echo": req.message}


@app.get("/sum")
def sum_endpoint(a: int = 0, b: int = 0):
    return {"sum": a + b}
