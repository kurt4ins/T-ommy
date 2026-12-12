"""Imports every module's tables so that ``Base.metadata`` is complete.

Used by Alembic and by tests. Application code never imports another module's models:
it goes through that module's ``interface``.
"""

from tnavigator.db import Base
from tnavigator.modules.accompaniment.infrastructure import models as accompaniment
from tnavigator.modules.accounts.infrastructure import models as accounts
from tnavigator.modules.agent.infrastructure import models as agent
from tnavigator.modules.catalog.infrastructure import models as catalog
from tnavigator.modules.planning.infrastructure import models as planning
from tnavigator.modules.profile.infrastructure import models as profile

__all__ = ["Base", "accompaniment", "accounts", "agent", "catalog", "planning", "profile"]
