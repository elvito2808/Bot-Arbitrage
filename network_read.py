"""Deadlines and cancellation for synchronous read-only network clients."""

from contextlib import contextmanager
from contextvars import ContextVar
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic
import socket


class RpcError(RuntimeError):
    pass


class TransportError(RpcError):
    """Application-generated network diagnostic with no response text or URL."""


_scope = ContextVar("network_read_scope", default=(float("inf"), None))


@contextmanager
def read_budget(seconds, stop=None):
    deadline, parent_stop = _scope.get()
    token = _scope.set((min(deadline, monotonic() + seconds), stop if stop is not None else parent_stop))
    try:
        yield
    finally:
        _scope.reset(token)


def remaining(timeout):
    deadline, stop = _scope.get()
    if stop is not None and stop.is_set():
        raise InterruptedError("shutdown requested")
    time_left = min(timeout, deadline - monotonic())
    if time_left <= 0:
        raise TimeoutError("read budget exhausted")
    return time_left


class ReadRequests:
    """Bound caller wait even when DNS or a streaming response ignores socket timeouts."""

    def __init__(self, capacity=1):
        self._slots = BoundedSemaphore(capacity)

    def call(self, operation, timeout, *, discard=None):
        _, stop = _scope.get()
        if stop is not None and stop.is_set():
            raise InterruptedError("shutdown requested")
        deadline = float("inf") if timeout is None else monotonic() + remaining(timeout)
        if not self._slots.acquire(blocking=False):
            raise TimeoutError("previous requests still in progress")
        done, lock = Event(), Lock()
        result = []
        abandoned = False

        def run():
            value = error = None
            try:
                value = operation(None if timeout is None else max(0.001, deadline - monotonic()))
            except Exception as caught:
                error = caught
            finally:
                with lock:
                    drop = abandoned
                    if not drop:
                        result.append((value, error))
                        self._slots.release()
                        done.set()
                try:
                    if drop and discard is not None and error is None:
                        discard(value)
                except Exception:
                    # The caller has already cancelled; never log a late connection object.
                    pass
                finally:
                    if drop:
                        self._slots.release()

        try:
            Thread(target=run, daemon=True, name="read-only-network").start()
        except RuntimeError:
            self._slots.release()
            raise
        while True:
            left = deadline - monotonic()
            stopped = stop is not None and stop.is_set()
            if stopped or left <= 0:
                with lock:
                    if result:
                        break
                    abandoned = True
                if stopped:
                    raise InterruptedError("shutdown requested")
                raise TimeoutError("request deadline exceeded")
            if done.wait(min(0.05, left)):
                break
        value, error = result[0]
        if error is not None:
            raise error
        return value


def dial(host, port, timeout, ipv4, *, trace=None):
    if not ipv4 and trace is None:
        return socket.create_connection((host, port), timeout)
    deadline = None if timeout is None else monotonic() + timeout
    if trace:
        trace.stage("dns")
    addresses = socket.getaddrinfo(host, port, socket.AF_INET if ipv4 else socket.AF_UNSPEC, socket.SOCK_STREAM)
    if trace:
        trace.stage("tcp")
    last_error = None
    for family, kind, proto, _, addr in addresses:
        stream = socket.socket(family, kind, proto)
        try:
            budget = None if deadline is None else deadline - monotonic()
            if budget is not None and budget <= 0:
                raise TimeoutError
            stream.settimeout(budget)
            stream.connect(addr)
            return stream
        except OSError as error:
            last_error = error
            stream.close()
    raise last_error or OSError("no usable address")
