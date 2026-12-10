"""Lists of values used by the accompaniment module."""

from enum import StrEnum


class EventType(StrEnum):
    """Known event types. The list is open: the database column has no CHECK."""

    DEADLINE_MOVED = "deadline_moved"
    RULE_CHANGED = "rule_changed"
    STEP_RESULT = "step_result"
    TIME_CHANGED = "time_changed"
    DEADLINE_MISSED = "deadline_missed"


class EventOrigin(StrEnum):
    CRAWLER = "crawler"
    USER = "user"
    SYSTEM = "system"
    STAFF = "staff"


class ImpactResolution(StrEnum):
    AUTO_APPLIED = "auto_applied"
    PROPOSED = "proposed"
    NO_CHANGE = "no_change"


class NotificationKind(StrEnum):
    DEADLINE_7D = "deadline_7d"
    DEADLINE_1D = "deadline_1d"
    WEEKLY_DIGEST = "weekly_digest"
    CHANGE = "change"
    RESULT_REQUEST = "result_request"
