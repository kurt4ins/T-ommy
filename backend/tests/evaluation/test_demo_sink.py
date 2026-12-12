"""Demo events for PostHog: marked as demo, spread over days, in the order they happened."""

from datetime import UTC, datetime, timedelta
from typing import Any

from evaluation.demo_sink import TIME_SCALE, DemoSink

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Client:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, dict[str, Any], datetime]] = []

    def capture(self, event: str, *, distinct_id: str, properties: dict[str, Any], timestamp: datetime) -> None:
        self.sent.append((event, distinct_id, properties, timestamp))


def sink(clock: Clock, client: Client | None = None, seed: int = 1) -> DemoSink:
    return DemoSink(None, "https://eu.i.posthog.com", days=28, seed=seed, client=client, clock=clock)


def test_every_event_and_person_is_marked_as_demo() -> None:
    client = Client()

    sink(Clock(), client).capture("strategy_selected", distinct_id="a", properties={"strategy": "exams"})

    ((_, _, properties, _),) = client.sent
    assert properties == {"strategy": "exams", "is_demo": True, "$set": {"is_demo": True}}


def test_person_gets_a_day_in_the_past_and_keeps_the_order_and_gaps_of_their_events() -> None:
    clock, client = Clock(), Client()
    demo = sink(clock, client)

    demo.capture("route_viewed", distinct_id="a", properties={})
    clock.now += timedelta(seconds=10)
    demo.capture("strategy_selected", distinct_id="a", properties={})

    first, second = (sent[3] for sent in client.sent)
    assert NOW - timedelta(days=28) <= first < NOW
    assert second - first == timedelta(seconds=10 * TIME_SCALE)


def test_people_are_spread_over_days_and_the_same_seed_gives_the_same_days() -> None:
    days = {sink(Clock(), Client())._start(f"person-{n}").date() for n in range(40)}

    assert len(days) > 10
    assert sink(Clock())._start("a") == sink(Clock())._start("a")
    assert sink(Clock(), seed=2)._start("a") != sink(Clock())._start("a")


def test_dry_run_only_counts() -> None:
    demo = sink(Clock())

    demo.capture("route_viewed", distinct_id="a", properties={})
    demo.capture("route_viewed", distinct_id="b", properties={})

    assert demo.sent == {"route_viewed": 2}
