"""Process-wide rotation for one Riffly worker, with cooperative deadlines."""
import logging
import time
from contextvars import ContextVar
from dataclasses import dataclass
from threading import RLock
from typing import Callable

import httpx

LOG = logging.getLogger(__name__)


class ProviderError(Exception):
    def __init__(self, message, *, retryable=True, retry_after=None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class Attempt:
    def __init__(self, timeout, cancel):
        self.deadline = time.monotonic() + timeout
        self.cancel = cancel


ATTEMPT: ContextVar[Attempt | None] = ContextVar("provider_attempt", default=None)


def checkpoint() -> None:
    if active := ATTEMPT.get():
        if active.cancel:
            active.cancel()
        if time.monotonic() >= active.deadline:
            raise ProviderError("El proveedor superó el tiempo máximo del intento.")


def remaining_seconds(default: float) -> float:
    checkpoint()
    active = ATTEMPT.get()
    limit = min(default, active.deadline - time.monotonic()) if active else default
    return max(0.01, limit)


def request_timeout(default: float) -> httpx.Timeout:
    limit = remaining_seconds(default)
    return httpx.Timeout(limit, connect=min(limit, 12))


def pause(seconds: float, cancel=None):
    until = time.monotonic() + seconds
    while (remaining := until - time.monotonic()) > 0:
        if cancel:
            cancel()
        checkpoint()
        time.sleep(min(0.1, remaining))


@dataclass(frozen=True)
class Policy:
    timeout: float = 65
    attempts: int = 2
    backoff: float = 0.75
    circuit_threshold: int = 2
    cooldown: float = 300
    min_interval: float = 0
    daily_limit: int = 0
    max_seconds: float = 600


@dataclass(frozen=True)
class Entry:
    id: str
    adapter: object
    policy: Policy
    # Positive estimated costs are explicitly rejected, not merely ranked lower.
    cost_micros: int = 0


@dataclass
class Health:
    failures: int = 0
    blocked_until: float = 0
    last_attempt: float | None = None
    day: int = -1
    attempts_today: int = 0


class Rotation:
    def __init__(self, max_stage_seconds: float = 180):
        self.health: dict[tuple[str, str], Health] = {}
        self.lock = RLock()
        self.max_stage_seconds = max_stage_seconds

    def execute(self, entries, stage: str, action: Callable, *, duration: float,
                preference: str | None = None, notify=None, cancel=None):
        if preference and preference != "auto":
            entries = sorted(entries, key=lambda entry: entry.id != preference)
        stage_end = time.monotonic() + self.max_stage_seconds
        errors = []

        def emit(entry, outcome, attempt, elapsed=0, reason=None):
            data = dict(stage=stage, provider=entry.adapter.name, provider_id=entry.id,
                        outcome=outcome, event=outcome, attempt=attempt, elapsed_ms=elapsed,
                        estimated_cost_usd=0, input_seconds=round(duration, 3))
            with self.lock:
                health = self.health.get((stage, entry.id))
                data["requests_today"] = health.attempts_today if health else 0
            if reason:
                data["reason"] = reason
            if notify:
                notify(data)
            LOG.info("provider stage=%s id=%s attempt=%s outcome=%s elapsed_ms=%d input_seconds=%.3f attempts_today=%d estimated_cost_usd=0",
                     stage, entry.id, attempt, outcome, elapsed, duration, data["requests_today"])

        for entry in entries:
            if cancel:
                cancel()
            policy = entry.policy
            if entry.cost_micros != 0 or duration > policy.max_seconds:
                emit(entry, "skipped", 0, reason="presupuesto o límite de duración")
                continue
            key = (stage, entry.id)
            for attempt_no in range(1, policy.attempts + 1):
                if cancel:
                    cancel()
                now = time.monotonic()
                remaining = stage_end - now
                if remaining <= 0:
                    break
                with self.lock:
                    health = self.health.setdefault(key, Health())
                    day = int(time.time() // 86400)
                    if day != health.day:
                        health.day, health.attempts_today = day, 0
                    blocked = now < health.blocked_until
                    too_soon = health.last_attempt is not None and now - health.last_attempt < policy.min_interval
                    quota = policy.daily_limit > 0 and health.attempts_today >= policy.daily_limit
                    if not (blocked or too_soon or quota):
                        health.attempts_today += 1
                        health.last_attempt = now
                if blocked or too_soon or quota:
                    emit(entry, "skipped", attempt_no, reason="circuito, frecuencia o cuota")
                    break
                emit(entry, "starting", attempt_no)
                token = ATTEMPT.set(Attempt(min(policy.timeout, remaining), cancel))
                try:
                    result = action(entry.adapter)
                    checkpoint()
                except ProviderError as error:
                    errors.append(str(error))
                    elapsed = round((time.monotonic() - now) * 1000)
                    with self.lock:
                        if error.retry_after is not None:
                            health.blocked_until = time.monotonic() + error.retry_after
                        if error.retryable:
                            health.failures += 1
                            if health.failures >= policy.circuit_threshold:
                                health.blocked_until = max(health.blocked_until, time.monotonic() + policy.cooldown)
                        available = time.monotonic() >= health.blocked_until
                    can_retry = error.retryable and available and attempt_no < policy.attempts
                    delay = max(policy.min_interval, policy.backoff * 2 ** (attempt_no - 1))
                    can_retry = can_retry and time.monotonic() + delay < stage_end
                    emit(entry, "retry" if can_retry else "failed", attempt_no, elapsed, str(error))
                else:
                    with self.lock:
                        health.failures = 0
                        health.blocked_until = 0
                    emit(entry, "ok", attempt_no, round((time.monotonic() - now) * 1000))
                    return result, entry
                finally:
                    ATTEMPT.reset(token)
                if not can_retry:
                    break
                pause(delay, cancel)
        if errors:
            raise ProviderError(errors[-1])
        raise ProviderError("No hay proveedores compatibles disponibles en este momento.")
