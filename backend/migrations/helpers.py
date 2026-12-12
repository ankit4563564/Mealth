"""Reusable migration operations that implement docs/database/DATABASE_CONVENTIONS.md."""

from alembic import op


def attach_updated_at_trigger(table: str) -> None:
    """Keep ``updated_at`` current on every UPDATE, including raw SQL updates."""
    op.execute(
        f"CREATE TRIGGER trg_{table}_set_updated_at BEFORE UPDATE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION mealth_set_updated_at()"
    )


def detach_updated_at_trigger(table: str) -> None:
    op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_set_updated_at ON {table}")
