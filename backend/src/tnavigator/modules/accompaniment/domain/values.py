"""Lists of values used by the accompaniment module."""

from enum import StrEnum


class EventType(StrEnum):
    """Known event types. The list is open: the database column has no CHECK."""

    DEADLINE_MOVED = "deadline_moved"
    RULE_CHANGED = "rule_changed"
    STEP_RESULT = "step_result"
    TIME_CHANGED = "time_changed"
    DEADLINE_MISSED = "deadline_missed"
    # The person added or removed a variant of the goal; planning reports it.
    GOAL_CHANGED = "goal_changed"
    # News a person tells about themselves through the profile.
    PROFILE_CHANGED = "profile_changed"
    ACHIEVEMENT_ADDED = "achievement_added"
    EXAM_SCORE_CHANGED = "exam_score_changed"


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


class NotificationStatus(StrEnum):
    """Life of a row in the reminder queue. The column is plain text without a CHECK."""

    PENDING = "pending"
    SENT = "sent"
    # No longer relevant: the step was finished, the deadline moved, the moment has passed.
    CANCELLED = "cancelled"
    # Telegram refused for good, for example the person blocked the bot.
    FAILED = "failed"


CHANNEL_TELEGRAM = "telegram"
OUTBOX_TOPIC_EVENT = "event"
