"""initial market data schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-10 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from investment_market_data.models import MarketDataBase

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in MarketDataBase.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            table.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table in reversed(MarketDataBase.metadata.sorted_tables):
        table.drop(bind=bind, checkfirst=True)
