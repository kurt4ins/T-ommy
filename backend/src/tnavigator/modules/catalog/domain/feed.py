"""Order of the feed shown to a person who has not chosen a goal yet."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from tnavigator.modules.catalog.domain.entities import Opportunity


def in_region(opportunity: Opportunity, region: str | None) -> bool:
    """False only when the opportunity names regions and the person's region is not among them."""
    if not region:
        return True
    wanted = region.casefold().strip()
    for requirement in opportunity.requirements:
        regions = (requirement.value or {}).get("regions") if requirement.type == "region" else None
        if isinstance(regions, list) and wanted not in {str(r).casefold().strip() for r in regions}:
            return False
    return True


def arrange_feed(opportunities: Sequence[Opportunity], *, limit: int) -> list[Opportunity]:
    """Mixes kinds so that reactions tell directions apart: one of each kind in turn, nearest deadline first."""
    by_kind: dict[str, list[Opportunity]] = defaultdict(list)
    for opportunity in sorted(opportunities, key=lambda o: (o.deadline_on or date.max, o.title)):
        by_kind[opportunity.kind].append(opportunity)
    queues = [by_kind[kind] for kind in sorted(by_kind)]
    feed: list[Opportunity] = []
    while len(feed) < limit and any(queues):
        for queue in queues:
            if queue and len(feed) < limit:
                feed.append(queue.pop(0))
    return feed
