"""Correct reconciliation summary metric naming and add net_cod_gap

Revision ID: 0002_summary_metrics
Revises: 0001_initial_schema
Create Date: 2026-10-26 21:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002_summary_metrics'
down_revision: Union[str, None] = '0001_initial_schema'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Rename total_net_discrepancy to total_absolute_cod_variance
    # Use batch_alter_table for SQLite compatibility in tests and direct alter in PostgreSQL
    with op.batch_alter_table('reconciliation_runs') as batch_op:
        batch_op.alter_column(
            'total_net_discrepancy',
            new_column_name='total_absolute_cod_variance',
            existing_type=sa.Numeric(precision=12, scale=2),
            existing_nullable=False,
            existing_server_default='0.00',
        )
        batch_op.add_column(
            sa.Column(
                'net_cod_gap',
                sa.Numeric(precision=12, scale=2),
                nullable=False,
                server_default='0.00',
            )
        )

    # 2. Backfill net_cod_gap for existing runs: total_expected_cod - total_collected_cod
    op.execute(
        sa.text("UPDATE reconciliation_runs SET net_cod_gap = total_expected_cod - total_collected_cod")
    )


def downgrade() -> None:
    """Downgrade path for 0002_summary_metrics.

    Information preservation note:
    - total_absolute_cod_variance is renamed back to total_net_discrepancy with zero data loss.
    - net_cod_gap column is dropped. Unavoidable column drop, but any historical value can be
      mathematically re-derived on demand as total_expected_cod - total_collected_cod.
    """
    with op.batch_alter_table('reconciliation_runs') as batch_op:
        batch_op.drop_column('net_cod_gap')
        batch_op.alter_column(
            'total_absolute_cod_variance',
            new_column_name='total_net_discrepancy',
            existing_type=sa.Numeric(precision=12, scale=2),
            existing_nullable=False,
            existing_server_default='0.00',
        )
