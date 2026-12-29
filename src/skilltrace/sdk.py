"""Trace lifecycle and task-local span context."""

import asyncio
import inspect
import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from time import monotonic_ns
from uuid import uuid4

from .privacy import Redactor
from .storage import LIFECYCLE, STATUSES, encode_event, open_new, utc_now, valid_id


def failure(error):
    return "cancelled" if isinstance(error, (KeyboardInterrupt, asyncio.CancelledError)) else "error"


class Trace:
    """Record one execution. Join worker work before leaving the run."""

    def __init__(self, directory=".skilltrace", *, name="run", run_id=None, redactor=None,
                 durable=False, attributes=None):
        self.run_id = uuid4().hex if run_id is None else run_id
        if not valid_id(self.run_id):
            raise ValueError("run_id must be a portable, non-sensitive identifier")
        basename = self.run_id.split(".")[0].upper()
        if basename in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                        *(f"LPT{i}" for i in range(1, 10))}:
            raise ValueError("run_id is a reserved Windows filename")
        self.path = Path(directory) / f"{self.run_id}.jsonl"
        self.redactor = redactor or Redactor()
        self._initial = dict(attributes or {}, name=name)
        self._durable = durable
        self._scope = ContextVar("skilltrace_scope", default=(None, None))
        self._lock = threading.RLock()
        self._writer = None
        self._used = False
        self._status = "ok"
        self._active = set()

    def __enter__(self):
        with self._lock:
            if self._used:
                raise RuntimeError("A Trace instance can only be entered once")
            self._used = True
            self._writer = open_new(self.path)
            self._start = monotonic_ns()
            try:
                self._emit("run.started", self._initial, scope=(None, None), tick=self._start)
            except BaseException:
                self._writer.close()
                self._writer = None
                raise
        return self

    def __exit__(self, exc_type, error, traceback):
        with self._lock:
            try:
                if error is not None:
                    self._status = failure(error)
                    self._record_error(error, scope=(None, None))
                if self._active and self._status == "ok":
                    self._status = "error"
                end = monotonic_ns()
                self._emit("run.finished", {"status": self._status, "duration_ns": end - self._start},
                           scope=(None, None), tick=end)
            finally:
                self._writer.close()
                self._writer = None

    async def __aenter__(self):
        return self.__enter__()

    async def __aexit__(self, *exc):
        return self.__exit__(*exc)

    def set_status(self, status):
        if status not in STATUSES:
            raise ValueError("Expected ok, error, cancelled, or blocked")
        with self._lock:
            if self._writer is None:
                raise RuntimeError("Trace is not active")
            self._status = status

    def _emit(self, event_type, attrs, origin="observed", scope=None, tick=None):
        with self._lock:
            if self._writer is None:
                raise RuntimeError("Trace is not active")
            span_id, parent_id = self._scope.get() if scope is None else scope
            clean = self.redactor.attributes(attrs)
            if event_type in ("run.finished", "span.finished"):
                clean.update(status=attrs["status"], duration_ns=attrs["duration_ns"])
            event = {
                "schema_version": "1.0", "event_id": uuid4().hex, "run_id": self.run_id,
                "timestamp": utc_now(), "event_type": event_type, "span_id": span_id,
                "parent_span_id": parent_id, "attributes": clean, "origin": origin,
                "offset_ns": (monotonic_ns() if tick is None else tick) - self._start,
            }
            self._writer.write(encode_event(event))
            self._writer.flush()
            if self._durable:
                os.fsync(self._writer.fileno())
            return event["event_id"]

    def event(self, event_type, attributes=None, *, origin="observed"):
        """Record a namespaced event in the current span."""
        if event_type in LIFECYCLE:
            raise ValueError("The SDK manages lifecycle events")
        with self._lock:
            span_id, _ = self._scope.get()
            if span_id is not None and span_id not in self._active:
                raise RuntimeError("The current span has finished")
            return self._emit(event_type, {} if attributes is None else attributes, origin)

    def _error_attributes(self, error):
        attrs = {"error_type": type(error).__name__}
        if self.redactor.capture_content:
            try:
                attrs["message"] = str(error)
            except Exception:
                pass
        return attrs

    def _record_error(self, error, *, scope=None):
        if self._writer is not None:
            return self._emit("error.recorded", self._error_attributes(error), scope=scope)

    def record_exception(self, error):
        return self.event("error.recorded", self._error_attributes(error))

    @contextmanager
    def span(self, name, *, kind="internal", attributes=None):
        """Record a nested span and preserve any exception raised by its body."""
        with self._lock:
            parent, _ = self._scope.get()
            if parent is not None and parent not in self._active:
                raise RuntimeError("The parent span has finished")
            span_id = uuid4().hex[:16]
            scope = (span_id, parent)
            start = monotonic_ns()
            self._emit("span.started", dict(attributes or {}, name=name, kind=kind), scope=scope, tick=start)
            self._active.add(span_id)
        token = self._scope.set(scope)
        status = "ok"
        try:
            yield span_id
        except BaseException as error:
            status = failure(error)
            with self._lock:
                self._record_error(error)
            raise
        finally:
            self._scope.reset(token)
            with self._lock:
                self._active.remove(span_id)
                if self._writer is not None:
                    end = monotonic_ns()
                    self._emit("span.finished", {"status": status, "duration_ns": end - start}, scope=scope, tick=end)

    def instrument(self, name=None, *, kind="internal"):
        """Decorate a synchronous function or coroutine."""
        def decorate(function):
            label = name or function.__name__
            if inspect.isgeneratorfunction(function) or inspect.isasyncgenfunction(function):
                raise TypeError("Wrap generator iteration in a span")
            if inspect.iscoroutinefunction(function):
                @wraps(function)
                async def async_call(*args, **kwargs):
                    with self.span(label, kind=kind):
                        return await function(*args, **kwargs)
                return async_call

            @wraps(function)
            def call(*args, **kwargs):
                with self.span(label, kind=kind):
                    return function(*args, **kwargs)
            return call
        return decorate
