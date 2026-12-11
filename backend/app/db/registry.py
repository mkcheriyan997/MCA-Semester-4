"""Import every model so Base.metadata is complete (Alembic, tests)."""

from app.db.base import Base
from app.modules.audit import models as _audit  # noqa: F401
from app.modules.governance import models as _governance  # noqa: F401
from app.modules.identity import models as _identity  # noqa: F401
from app.modules.knowledge import models as _knowledge  # noqa: F401

metadata = Base.metadata
