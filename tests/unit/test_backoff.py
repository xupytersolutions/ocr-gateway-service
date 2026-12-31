import random

from app.core.backoff import jittered_backoff


class MaxRng:
    def uniform(self, a: float, b: float) -> float:
        return b


def test_backoff_within_full_jitter_bounds() -> None:
    rng = random.Random(42)
    for attempt in range(1, 6):
        delay = jittered_backoff(attempt, base_seconds=2.0, cap_seconds=100.0, rng=rng)
        ceiling = min(100.0, 2.0 * 2 ** (attempt - 1))
        assert 0 <= delay <= ceiling


def test_backoff_caps_exponential_growth() -> None:
    assert jittered_backoff(1, base_seconds=5, cap_seconds=300, rng=MaxRng()) == 5
    assert jittered_backoff(3, base_seconds=5, cap_seconds=300, rng=MaxRng()) == 20
    assert jittered_backoff(10, base_seconds=5, cap_seconds=300, rng=MaxRng()) == 300
