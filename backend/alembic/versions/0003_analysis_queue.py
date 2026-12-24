"""Cola de análisis (pgconveyor) en PostgreSQL

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import pgconveyor
from alembic import context, op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":  # SQLite (demo) procesa los análisis sin cola
        return
    if context.is_offline_mode():
        op.execute("-- pgconveyor.migrate() crea aquí el esquema `conveyor`; necesita una conexión")
        return

    pgconveyor.migrate(bind.connection.driver_connection)
    # Until now analyses ran inside the request, so an unfinished one was interrupted: queue it again.
    op.execute(
        """
        SELECT conveyor.enqueue('analysis', 'dermai.analyze_image', jsonb_build_object('analysis_id', id),
                                max_attempts => 4)
        FROM analyses
        WHERE status IN ('pending', 'processing')
        ORDER BY created_at
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # The role conveyor_worker stays: it belongs to the server, and other databases may use it.
        op.execute("DROP SCHEMA conveyor CASCADE")
