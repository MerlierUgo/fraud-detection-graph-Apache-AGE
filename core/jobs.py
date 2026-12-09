"""Batch job conventions shared by every pipeline step.

* Exit codes: 0 OK, 1 blocking error, 2 warning (the scheduler, UC4/Automic in production,
  decides what to do with each code: stop the chain on 1, alert but continue on 2).
* Each execution has a `run_id` (uuid), recorded in `ops.job_runs` with its status, arguments
  and metrics, and present in every log line.
* Logs are JSON, one object per line on stdout: easy to ship and query once running on
  Kubernetes (phase 6).
* Jobs are idempotent: running one twice on the same input changes nothing the second time.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from core.config import Role
from core.db import connect

OK, BLOCKING, WARNING = 0, 1, 2
_STATUS = {OK: "ok", BLOCKING: "failed", WARNING: "warning"}


class JobError(RuntimeError):
    """Blocking error with a message meant for the operator (exit code 1, no traceback)."""


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "job": getattr(record, "job", None),
            "run_id": getattr(record, "run_id", None),
            "msg": record.getMessage(),
        }
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str, ensure_ascii=False)


@dataclass
class JobContext:
    name: str
    run_id: uuid.UUID
    log: logging.LoggerAdapter
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def info(self, msg: str, **fields: Any) -> None:
        self.log.info(msg, extra={"fields": fields})

    def warn(self, msg: str, **fields: Any) -> None:
        """Record a non-blocking problem: the job will end with exit code 2."""
        self.warnings.append(msg)
        self.log.warning(msg, extra={"fields": fields})


class _JobAdapter(logging.LoggerAdapter):
    """Adds job / run_id to every record and keeps the caller's `extra` (the stdlib adapter
    replaces it before Python 3.13)."""

    def process(self, msg, kwargs):
        kwargs["extra"] = {**(kwargs.get("extra") or {}), **self.extra}
        return msg, kwargs


def _logger(name: str, run_id: uuid.UUID) -> logging.LoggerAdapter:
    logger = logging.getLogger(f"job.{name}")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return _JobAdapter(logger, {"job": name, "run_id": str(run_id)})


def _record_start(ctx: JobContext, args: dict) -> None:
    with connect(Role.PIPELINE, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO ops.job_runs (run_id, job_name, args) VALUES (%s, %s, %s)",
            (ctx.run_id, ctx.name, json.dumps(args, default=str)),
        )


def _record_end(ctx: JobContext, code: int, error: str | None) -> None:
    with connect(Role.PIPELINE, autocommit=True) as conn:
        conn.execute(
            "UPDATE ops.job_runs SET ended_at = now(), status = %s, return_code = %s, "
            "metrics = %s, error = %s WHERE run_id = %s",
            (_STATUS[code], code, json.dumps(ctx.metrics, default=str), error, ctx.run_id),
        )


def run_job(
    name: str,
    body: Callable[[JobContext], None],
    *,
    args: dict | None = None,
    bootstrap: Callable[[], None] | None = None,
) -> int:
    """Run `body` as a tracked job and return its exit code (never raises).

    `bootstrap` runs before the run is recorded (e.g. create the ops tables themselves).
    """
    ctx = JobContext(name, uuid.uuid4(), _logger(name, uuid.UUID(int=0)))
    ctx.log = _logger(name, ctx.run_id)
    t0 = time.perf_counter()
    code, error = OK, None
    try:
        if bootstrap is not None:
            bootstrap()
        _record_start(ctx, args or {})
    except Exception as exc:  # database down, DDL error: nothing can be recorded
        ctx.log.error("job could not start", extra={"fields": {"error": str(exc)}})
        return BLOCKING
    ctx.info("job started", args=args or {})
    try:
        body(ctx)
        code = WARNING if ctx.warnings else OK
    except JobError as exc:
        code, error = BLOCKING, str(exc)
        ctx.log.error(error)
    except Exception as exc:
        code, error = BLOCKING, f"{type(exc).__name__}: {exc}"
        ctx.log.error("unexpected error", extra={"fields": {"exc": traceback.format_exc()}})
    ctx.metrics["duration_s"] = round(time.perf_counter() - t0, 2)
    try:
        _record_end(ctx, code, error)
    except Exception as exc:
        ctx.log.error("could not record job end", extra={"fields": {"error": str(exc)}})
        code = BLOCKING
    ctx.info("job finished", status=_STATUS[code], return_code=code, metrics=ctx.metrics)
    return code
