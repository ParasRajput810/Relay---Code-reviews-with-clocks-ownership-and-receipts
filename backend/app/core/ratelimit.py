from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class TokenBucket:
    name: str
    per_hour: int
    capacity: int
    tokens: float = field(init=False)
    updated: float = field(init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)
    waits: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.tokens = float(self.capacity)
        self.updated = time.monotonic()

    @property
    def _refill_per_second(self) -> float:
        return self.per_hour / 3600.0

    async def take(self, cost: int = 1) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                elapsed = now - self.updated
                self.updated = now
                self.tokens = min(
                    self.capacity, self.tokens + elapsed * self._refill_per_second
                )

                if self.tokens >= cost:
                    self.tokens -= cost
                    return

                shortfall = cost - self.tokens
                delay = shortfall / self._refill_per_second
                self.waits += 1
                if self.waits % 10 == 1:
                    log.warning(
                        "%s rate budget exhausted; holding %.1fs. Something is "
                        "calling far more than it needs to.",
                        self.name,
                        delay,
                    )
                await asyncio.sleep(min(delay, 30))

    def snapshot(self) -> dict:
        return {
            "name": self.name,
            "tokens_left": round(self.tokens, 1),
            "capacity": self.capacity,
            "per_hour": self.per_hour,
            "times_throttled": self.waits,
        }


BITBUCKET = TokenBucket(name="Bitbucket", per_hour=300, capacity=60)
JIRA = TokenBucket(name="Jira", per_hour=400, capacity=80)


def snapshot() -> dict:
    return {"bitbucket": BITBUCKET.snapshot(), "jira": JIRA.snapshot()}