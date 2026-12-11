"""What a person names when adding a variant to a goal."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NewVariant:
    """A program (for a university goal) or an opportunity (an internship). Exactly one id is set."""

    program_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    funding: str | None = None
    """``budget`` or ``paid`` for a program; budget when not given."""
