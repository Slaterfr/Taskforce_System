"""add group discord channel fields

Revision ID: b52e89d13456
Revises: a41f87c12b03
Create Date: 2026-10-29 14:40:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b52e89d13456'
down_revision: Union[str, Sequence[str], None] = 'a41f87c12b03'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table('groups'):
        return

    existing_cols = {c['name'] for c in insp.get_columns('groups')}
    # Add ranks_channel_id, activity_channel_id, and webhook_channel_id idempotently
    with op.batch_alter_table('groups') as batch_op:
        if 'ranks_channel_id' not in existing_cols:
            batch_op.add_column(sa.Column('ranks_channel_id', sa.String(length=50), nullable=True))
        if 'activity_channel_id' not in existing_cols:
            batch_op.add_column(sa.Column('activity_channel_id', sa.String(length=50), nullable=True))
        if 'webhook_channel_id' not in existing_cols:
            batch_op.add_column(sa.Column('webhook_channel_id', sa.String(length=50), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table('groups'):
        return

    existing_cols = {c['name'] for c in insp.get_columns('groups')}
    with op.batch_alter_table('groups') as batch_op:
        if 'webhook_channel_id' in existing_cols:
            batch_op.drop_column('webhook_channel_id')
        if 'activity_channel_id' in existing_cols:
            batch_op.drop_column('activity_channel_id')
        if 'ranks_channel_id' in existing_cols:
            batch_op.drop_column('ranks_channel_id')
