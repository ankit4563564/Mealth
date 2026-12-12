"""Import every model here so Alembic autogeneration sees the full metadata."""

from app.db.base import Base
from app.workers.models import BackgroundJob

__all__ = ["BackgroundJob", "Base"]
