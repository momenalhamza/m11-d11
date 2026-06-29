"""YOUR self-tests for the toy-service instrumentation.

Per the drill guide, write at least 4 substantive test functions, each with at
least one `assert`. The autograder enforces the structure via AST
(`test_learner_self_test_exists_and_passes`).

Required coverage:
  1. After 3 calls to POST /echo and 2 calls to GET /sum, GET /metrics returns 200.
  2. The /metrics body contains the three metric names.
  3. The /metrics body contains a line for requests_total{path="/echo",status="200"} with value >= 3.
  4. Every non-/metrics response has an X-Request-ID response header that is non-empty.
"""

import re
import sys

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY


def _fresh_client():
    """Return a TestClient with a freshly imported app (metrics registry cleared)."""
    for collector in list(REGISTRY._collector_to_names.keys()):
        try:
            REGISTRY.unregister(collector)
        except Exception:
            pass
    if "app" in sys.modules:
        del sys.modules["app"]
    from app import app as fastapi_app
    return TestClient(fastapi_app)


def test_metrics_endpoint_returns_200_after_traffic():
    """GET /metrics returns 200 after 3 calls to /echo and 2 calls to /sum."""
    client = _fresh_client()
    for _ in range(3):
        client.post("/echo", json={"message": "hello"})
    for _ in range(2):
        client.get("/sum", params={"a": 1, "b": 2})
    resp = client.get("/metrics")
    assert resp.status_code == 200


def test_metrics_body_contains_three_metric_families():
    """The /metrics body contains requests_total, request_latency_seconds, inflight_requests."""
    client = _fresh_client()
    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    assert "requests_total" in body
    assert "request_latency_seconds" in body
    assert "inflight_requests" in body


def test_echo_counter_has_expected_value():
    """After 3 calls to /echo, requests_total{path="/echo",status="200"} >= 3."""
    client = _fresh_client()
    for _ in range(3):
        client.post("/echo", json={"message": "test"})
    body = client.get("/metrics").text
    pattern = re.compile(
        r'^requests_total\{(?=[^}]*path="/echo")(?=[^}]*status=)[^}]*\}\s+([0-9.eE+-]+)',
        re.MULTILINE,
    )
    m = pattern.search(body)
    assert m, 'No requests_total line found for path="/echo"'
    value = float(m.group(1))
    assert value >= 3, f"Expected >= 3 but got {value}"


def test_x_request_id_header_set_on_every_non_metrics_response():
    """Every non-/metrics response carries a non-empty X-Request-ID header."""
    client = _fresh_client()
    resp_echo = client.post("/echo", json={"message": "check"})
    resp_sum = client.get("/sum", params={"a": 5, "b": 5})
    for resp, label in [(resp_echo, "POST /echo"), (resp_sum, "GET /sum")]:
        rid = resp.headers.get("x-request-id") or resp.headers.get("X-Request-ID")
        assert rid, f"{label} response is missing X-Request-ID header"
        assert len(rid) > 0, f"{label} X-Request-ID header is empty"
