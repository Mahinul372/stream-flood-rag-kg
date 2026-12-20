"""Bounded retry with injected sleeper (deterministic in tests)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    initial_delay_seconds: float = 0.1
    multiplier: float = 2.0
    max_delay_seconds: float = 5.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.initial_delay_seconds < 0 or self.max_delay_seconds < 0:
            raise ValueError("delays must be nonnegative")
        if self.multiplier < 1:
            raise ValueError("multiplier must be >= 1")

    def delay_before_attempt(self, attempt: int) -> float:
        """Delay before retry number `attempt` (1 = first retry)."""
        if attempt < 1:
            raise ValueError("attempt must be >= 1")
        return min(self.max_delay_seconds,
                   self.initial_delay_seconds * self.multiplier ** (attempt - 1))


def retry_call(fn: Callable[[], T], policy: RetryPolicy | None = None, *,
               sleeper: Callable[[float], None] = time.sleep,
               retryable: tuple[type[BaseException], ...] = (Exception,),
               on_retry: Callable[[int, BaseException, float], None] | None = None) -> T:
    """Call `fn`, retrying retryable failures up to policy.max_attempts.

    The final failure is re-raised unchanged. `sleeper` is injected so
    tests record delays instead of sleeping.
    """
    policy = policy or RetryPolicy()
    attempt = 0
    while True:
        attempt += 1
        try:
            return fn()
        except retryable as exc:
            if attempt >= policy.max_attempts:
                raise
            delay = policy.delay_before_attempt(attempt)
            if on_retry is not None:
                on_retry(attempt, exc, delay)
            sleeper(delay)
