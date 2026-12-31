from __future__ import annotations

import random
from typing import Protocol


class UniformRng(Protocol):
    def uniform(self, a: float, b: float) -> float: ...


def jittered_backoff(
    attempt: int,
    *,
    base_seconds: float,
    cap_seconds: float,
    rng: UniformRng | None = None,
) -> float:
    """Full-jitter exponential backoff.

    ``attempt`` is the 1-based retry count: the first retry waits up to
    ``base_seconds``. The upper bound doubles per attempt and is capped.
    """
    source = rng or random
    exponent = max(0, attempt - 1)
    ceiling = min(cap_seconds, base_seconds * (2**exponent))
    return source.uniform(0, ceiling)
