"""Where the demo events of ``make analytics-demo`` go: PostHog, with the demo mark and moved timestamps."""

import hashlib
import random
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

TIME_SCALE = 30
"""One second of the run becomes this many seconds of the demo person's life."""


class DemoSink:
    """Sends to PostHog with the demo mark and a timestamp moved into the person's own day."""

    def __init__(
        self,
        api_key: str | None,
        host: str,
        *,
        days: int,
        seed: int,
        client: Any = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        from posthog import Posthog  # noqa: PLC0415

        # Without a key (``--dry-run``) the events are only counted.
        if client is None and api_key:
            client = Posthog(api_key, host=host, disable_geoip=True, enable_exception_autocapture=False)
        self._client = client
        self._clock = clock
        self._days = days
        self._seed = seed
        self._first: dict[str, tuple[datetime, datetime]] = {}
        self.sent: Counter[str] = Counter()

    def _start(self, distinct_id: str) -> datetime:
        digest = hashlib.sha256(f"{self._seed}:{distinct_id}".encode()).digest()
        pick = random.Random(digest)  # noqa: S311 - spreads demo people over days, nothing secret
        days_ago = pick.uniform(0.5, self._days)
        hour = pick.choice((9, 11, 14, 16, 18, 20, 21))
        day = self._clock() - timedelta(days=days_ago)
        return day.replace(hour=hour, minute=pick.randrange(60), second=0, microsecond=0)

    def _timestamp(self, distinct_id: str) -> datetime:
        now = self._clock()
        if distinct_id not in self._first:
            self._first[distinct_id] = (now, self._start(distinct_id))
        real_start, demo_start = self._first[distinct_id]
        return min(demo_start + (now - real_start) * TIME_SCALE, now)

    def capture(self, event: str, *, distinct_id: str, properties: dict[str, Any]) -> None:
        marked = {**properties, "is_demo": True, "$set": {"is_demo": True}}
        timestamp = self._timestamp(distinct_id)
        if self._client is not None:
            self._client.capture(event, distinct_id=distinct_id, properties=marked, timestamp=timestamp)
        self.sent[event] += 1

    def shutdown(self) -> None:
        if self._client is not None:
            self._client.shutdown()
