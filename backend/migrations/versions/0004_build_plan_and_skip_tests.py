"""Add build_plan and skip_tests to projects and deployments

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-28 12:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Use generic JSON or JSONB for Postgres
    op.add_column('projects', sa.Column('build_plan', sa.JSON().with_variant(postgresql.JSONB, "postgresql"), nullable=True))
    op.add_column('projects', sa.Column('skip_tests', sa.Boolean(), nullable=False, server_default='false'))
    op.add_column('deployments', sa.Column('skip_tests', sa.Boolean(), nullable=False, server_default='false'))


def downgrade() -> None:
    op.drop_column('deployments', 'skip_tests')
    op.drop_column('projects', 'skip_tests')
    op.drop_column('projects', 'build_plan')
