"""add is_sync_enabled and is_manual_override flags

Revision ID: 0002_security_master_flags
Revises: 0001_initial_schema
Create Date: 2026-12-10 00:10:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002_security_master_flags"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(inspector: sa.Inspector, table_name: str, column_name: str) -> bool:
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _column_exists(inspector, "assets", "is_manual_override"):
        op.add_column(
            "assets",
            sa.Column(
                "is_manual_override",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )

    if not _column_exists(inspector, "asset_listings", "is_sync_enabled"):
        op.add_column(
            "asset_listings",
            sa.Column(
                "is_sync_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
        )

    if not _column_exists(inspector, "asset_listings", "is_manual_override"):
        op.add_column(
            "asset_listings",
            sa.Column(
                "is_manual_override",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _column_exists(inspector, "asset_listings", "is_manual_override"):
        op.drop_column("asset_listings", "is_manual_override")
    if _column_exists(inspector, "asset_listings", "is_sync_enabled"):
        op.drop_column("asset_listings", "is_sync_enabled")
    if _column_exists(inspector, "assets", "is_manual_override"):
        op.drop_column("assets", "is_manual_override")
