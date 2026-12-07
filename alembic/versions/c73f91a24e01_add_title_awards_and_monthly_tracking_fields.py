"""add title_awards, monthly tracking fields, titles, rank_permissions, and discord_group_id

Revision ID: c73f91a24e01
Revises: b52e89d13456
Create Date: 2026-12-06 20:50:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c73f91a24e01'
down_revision: Union[str, Sequence[str], None] = 'b52e89d13456'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(insp, name: str) -> bool:
    return insp.has_table(name)


def _has_col(insp, table: str, col: str) -> bool:
    return any(c['name'] == col for c in insp.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1. Ensure groups.discord_group_id exists
    if _has_table(insp, 'groups') and not _has_col(insp, 'groups', 'discord_group_id'):
        with op.batch_alter_table('groups') as batch_op:
            batch_op.add_column(sa.Column('discord_group_id', sa.String(length=50), nullable=True))

    # 2. Ensure monthly_activity_entries has month_key and activity_entry_id
    if _has_table(insp, 'monthly_activity_entries'):
        with op.batch_alter_table('monthly_activity_entries') as batch_op:
            if not _has_col(insp, 'monthly_activity_entries', 'activity_entry_id'):
                batch_op.add_column(sa.Column('activity_entry_id', sa.Integer(), nullable=True))
            if not _has_col(insp, 'monthly_activity_entries', 'month_key'):
                batch_op.add_column(sa.Column('month_key', sa.String(length=7), nullable=True))

    # 3. Ensure titles table exists
    if not _has_table(insp, 'titles'):
        op.create_table(
            'titles',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('tenant_id', sa.Integer(), nullable=False, server_default='1', index=True),
            sa.Column('name', sa.String(length=100), nullable=False, index=True),
            sa.Column('description', sa.String(length=255), nullable=True),
            sa.Column('activity_required', sa.String(length=100), nullable=False),
            sa.Column('quantity_required', sa.Integer(), nullable=False, server_default='5'),
            sa.Column('period_type', sa.String(length=50), nullable=False, server_default='monthly'),
            sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )

    # 4. Create title_awards table (persistent monthly & cycle accolades)
    if not _has_table(insp, 'title_awards'):
        op.create_table(
            'title_awards',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('tenant_id', sa.Integer(), nullable=False, server_default='1', index=True),
            sa.Column('title_id', sa.Integer(), sa.ForeignKey('titles.id'), nullable=True, index=True),
            sa.Column('title_name', sa.String(length=100), nullable=False, index=True),
            sa.Column('member_id', sa.Integer(), sa.ForeignKey('members.id'), nullable=False, index=True),
            sa.Column('member_name', sa.String(length=120), nullable=False),
            sa.Column('period_type', sa.String(length=50), nullable=False, server_default='monthly'),
            sa.Column('month_key', sa.String(length=7), nullable=False, index=True),
            sa.Column('ac_period_id', sa.Integer(), sa.ForeignKey('ac_periods.id'), nullable=True, index=True),
            sa.Column('achieved_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('awarded_by', sa.String(length=100), nullable=False, server_default='HC Team'),
            sa.Column('awarded_at', sa.DateTime(), nullable=False),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
            sa.Column('notes', sa.String(length=255), nullable=True),
        )

    # 5. Ensure rank_permissions table exists
    if not _has_table(insp, 'rank_permissions'):
        op.create_table(
            'rank_permissions',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('tenant_id', sa.Integer(), nullable=False, server_default='1', index=True),
            sa.Column('role_id', sa.Integer(), nullable=False, index=True),
            sa.Column('role_name', sa.String(length=100), nullable=False),
            sa.Column('rank_number', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('can_promote', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('can_log_activity', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('can_delete_activity', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('can_view_data', sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column('can_manage_ac', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('is_hct', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if _has_table(insp, 'title_awards'):
        op.drop_table('title_awards')
    if _has_table(insp, 'monthly_activity_entries'):
        with op.batch_alter_table('monthly_activity_entries') as batch_op:
            if _has_col(insp, 'monthly_activity_entries', 'month_key'):
                batch_op.drop_column('month_key')
            if _has_col(insp, 'monthly_activity_entries', 'activity_entry_id'):
                batch_op.drop_column('activity_entry_id')
