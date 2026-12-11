"""The synthetic data set is what the task asks for, and every name in it exists in the catalog it is played on."""

from collections import Counter

import pytest

from evaluation import world
from evaluation.dataset import CatalogMode, fits, load_catalog_supplement, load_events, load_people


def test_data_set_has_the_agreed_size_and_covers_both_tracks_and_every_source() -> None:
    people, events = load_people(), load_events()

    assert 20 <= len(people) <= 30
    assert 10 <= len(events) <= 15
    tracks = Counter(person.track for person in people)
    assert tracks["school"] >= 8
    assert tracks["spo"] >= 8
    assert {event.source for event in events} == {"crawler", "user", "system", "staff"}
    assert len({person.id for person in people}) == len(people)
    assert len({event.id for event in events}) == len(events)
    assert any(person.goal.type == "exploration" for person in people)


def test_supplement_is_marked_as_synthetic() -> None:
    assert "синтетич" in str(load_catalog_supplement().get("about", "")).lower()


@pytest.mark.parametrize("mode", list(CatalogMode))
async def test_every_goal_and_event_names_records_of_its_catalog(mode: CatalogMode) -> None:
    index = await world.load_catalog(mode)

    for person in load_people():
        if not fits(person.catalog, mode):
            continue
        for organization, name in person.goal.programs:
            assert (organization, name) in index.programs, person.id
        for title in person.goal.opportunities:
            assert title in index.opportunities, person.id
    for event in load_events():
        if fits(event.catalog, mode) and "opportunity" in event.params:
            assert event.params["opportunity"] in index.opportunities, event.id
