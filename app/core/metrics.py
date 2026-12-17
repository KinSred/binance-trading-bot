"""Lightweight, dependency-free Prometheus metrics registry and instrumentation helpers."""

from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from collections.abc import Callable
from functools import wraps
from typing import Any, Protocol

logger = logging.getLogger(__name__)

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
_METRIC_NAME_RE = re.compile(r"[^a-zA-Z0-9_:]")
_LABEL_NAME_RE = re.compile(r"[^a-zA-Z0-9_]")
DEFAULT_DURATION_BUCKETS_MS: tuple[float, ...] = (
    5.0,
    10.0,
    25.0,
    50.0,
    100.0,
    250.0,
    500.0,
    1000.0,
    2500.0,
    5000.0,
)


class Metrics(Protocol):
    def increment_counter(self, name: str, tags: dict[str, str] | None = None) -> None: ...

    def observe_duration(self, name: str, value_ms: float, tags: dict[str, str] | None = None) -> None: ...

    def set_gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None: ...


class NoOpMetrics:
    """A no-op metrics implementation that logs at debug level for local testing."""

    def increment_counter(self, name: str, tags: dict[str, str] | None = None) -> None:
        logger.debug(f"METRIC INC {name} tags={tags}")

    def observe_duration(self, name: str, value_ms: float, tags: dict[str, str] | None = None) -> None:
        logger.debug(f"METRIC DURATION {name}={value_ms}ms tags={tags}")

    def set_gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        logger.debug(f"METRIC GAUGE {name}={value} tags={tags}")


def _sanitize_metric_name(name: str) -> str:
    cleaned = _METRIC_NAME_RE.sub("_", name.strip())
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"btb_{cleaned}"
    return cleaned


def _normalize_tags(tags: dict[str, str] | None) -> tuple[tuple[str, str], ...]:
    if not tags:
        return ()
    normalized: list[tuple[str, str]] = []
    for k, v in sorted(tags.items()):
        key = _LABEL_NAME_RE.sub("_", str(k).strip())
        if not key or key[0].isdigit():
            key = f"l_{key}"
        normalized.append((key, str(v)))
    return tuple(normalized)


def _format_labels(labels: tuple[tuple[str, str], ...], extra: tuple[str, str] | None = None) -> str:
    all_labels = list(labels)
    if extra is not None:
        all_labels.append(extra)
    if not all_labels:
        return ""
    parts: list[str] = []
    for k, v in all_labels:
        escaped = v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        parts.append(f'{k}="{escaped}"')
    return "{" + ",".join(parts) + "}"


class PrometheusMetrics:
    """Thread-safe in-process Prometheus exposition metrics collector."""

    def __init__(self, duration_buckets_ms: tuple[float, ...] = DEFAULT_DURATION_BUCKETS_MS) -> None:
        self._lock = threading.Lock()
        self._buckets = tuple(sorted(duration_buckets_ms))
        self._counters: dict[str, dict[tuple[tuple[str, str], ...], float]] = {}
        self._gauges: dict[str, dict[tuple[tuple[str, str], ...], float]] = {}
        self._histograms: dict[str, dict[tuple[tuple[str, str], ...], dict[str, Any]]] = {}
        self._help: dict[str, str] = {}

    def register_help(self, name: str, help_text: str) -> None:
        metric = _sanitize_metric_name(name)
        with self._lock:
            self._help[metric] = help_text

    def increment_counter(
        self,
        name: str,
        tags: dict[str, str] | None = None,
        amount: float = 1.0,
    ) -> None:
        metric = _sanitize_metric_name(name)
        label_key = _normalize_tags(tags)
        with self._lock:
            series = self._counters.setdefault(metric, {})
            series[label_key] = series.get(label_key, 0.0) + float(amount)

    def set_gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        metric = _sanitize_metric_name(name)
        label_key = _normalize_tags(tags)
        with self._lock:
            series = self._gauges.setdefault(metric, {})
            series[label_key] = float(value)

    def observe_duration(self, name: str, value_ms: float, tags: dict[str, str] | None = None) -> None:
        metric = _sanitize_metric_name(name)
        label_key = _normalize_tags(tags)
        val = max(0.0, float(value_ms))
        with self._lock:
            series = self._histograms.setdefault(metric, {})
            entry = series.get(label_key)
            if entry is None:
                entry = {
                    "buckets": {b: 0 for b in self._buckets},
                    "count": 0,
                    "sum": 0.0,
                }
                series[label_key] = entry
            for bound in self._buckets:
                if val <= bound:
                    entry["buckets"][bound] += 1
            entry["count"] += 1
            entry["sum"] += val

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()

    def render_prometheus(self) -> str:
        """Render all recorded metrics in Prometheus text exposition format 0.0.4."""
        lines: list[str] = []
        with self._lock:
            for metric in sorted(self._counters):
                help_text = self._help.get(metric, f"Counter metric {metric}")
                lines.append(f"# HELP {metric} {help_text}")
                lines.append(f"# TYPE {metric} counter")
                for label_key, val in sorted(self._counters[metric].items()):
                    lines.append(f"{metric}{_format_labels(label_key)} {val:g}")

            for metric in sorted(self._gauges):
                help_text = self._help.get(metric, f"Gauge metric {metric}")
                lines.append(f"# HELP {metric} {help_text}")
                lines.append(f"# TYPE {metric} gauge")
                for label_key, val in sorted(self._gauges[metric].items()):
                    lines.append(f"{metric}{_format_labels(label_key)} {val:g}")

            for metric in sorted(self._histograms):
                help_text = self._help.get(metric, f"Duration histogram metric {metric} (ms)")
                lines.append(f"# HELP {metric} {help_text}")
                lines.append(f"# TYPE {metric} histogram")
                for label_key, entry in sorted(self._histograms[metric].items()):
                    for bound in self._buckets:
                        cnt = entry["buckets"][bound]
                        lines.append(f"{metric}_bucket{_format_labels(label_key, ('le', f'{bound:g}'))} {cnt}")
                    lines.append(f"{metric}_bucket{_format_labels(label_key, ('le', '+Inf'))} {entry['count']}")
                    lines.append(f"{metric}_sum{_format_labels(label_key)} {entry['sum']:.6f}")
                    lines.append(f"{metric}_count{_format_labels(label_key)} {entry['count']}")

        return "\n".join(lines) + "\n" if lines else "# No metrics recorded yet\n"


_prometheus_metrics = PrometheusMetrics()
_prometheus_metrics.register_help("btb_http_requests_total", "Total HTTP requests handled by FastAPI")
_prometheus_metrics.register_help("btb_http_request_duration_ms", "HTTP request latency in milliseconds")
_prometheus_metrics.register_help("btb_candles_processed_total", "Total closed market candles processed")
_prometheus_metrics.register_help("btb_signals_generated_total", "Total strategy signals generated")
_prometheus_metrics.register_help("btb_risk_rejections_total", "Total signals rejected by RiskEngine")
_prometheus_metrics.register_help("btb_proposals_created_total", "Total trade proposals created")
_prometheus_metrics.register_help("btb_backtests_executed_total", "Total historical backtest runs executed")
_prometheus_metrics.register_help("btb_kill_switch_active", "Whether the persistent kill switch is currently engaged (1=active, 0=inactive)")
_prometheus_metrics.register_help("btb_bot_paused", "Whether the trading pipeline is paused (1=paused, 0=running)")
_prometheus_metrics.register_help("btb_account_equity_usd", "Current tracked account equity in USD")

# Global default metrics collector
_default_metrics: Metrics = _prometheus_metrics


def get_prometheus_metrics() -> PrometheusMetrics:
    return _prometheus_metrics


def get_default_metrics() -> Metrics:
    return _default_metrics


def set_default_metrics(metrics: Metrics) -> None:
    global _default_metrics
    _default_metrics = metrics


def time_execution(metric_name: str) -> Callable[[Any], Any]:
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                duration_ms = (time.perf_counter() - start) * 1000
                _default_metrics.observe_duration(metric_name, duration_ms)

        @wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return await func(*args, **kwargs)
            finally:
                duration_ms = (time.perf_counter() - start) * 1000
                _default_metrics.observe_duration(metric_name, duration_ms)

        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator
