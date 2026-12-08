"""Add runtime deployment fields

Revision ID: 0003
Revises: 4e2e202dfb94
Create Date: 2026-11-17 07:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, None] = '4e2e202dfb94'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('deployment_environments', sa.Column('container_id', sa.String(80), nullable=True))
    op.add_column('deployment_environments', sa.Column('container_name', sa.String(200), nullable=True))
    op.add_column('deployment_environments', sa.Column('host_port', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('deployment_environments', 'host_port')
    op.drop_column('deployment_environments', 'container_name')
    op.drop_column('deployment_environments', 'container_id')
