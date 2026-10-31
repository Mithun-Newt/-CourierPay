"""Initial schema for CourierPay

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-10-12 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001_initial_schema'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. import_batches
    op.create_table(
        'import_batches',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('file_hash', sa.String(length=64), nullable=False),
        sa.Column('import_type', sa.String(length=20), nullable=False),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('total_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('accepted_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('quarantined_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('rejected_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('summary', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_import_batches_file_hash'), 'import_batches', ['file_hash'], unique=False)
    op.create_index(op.f('ix_import_batches_import_type'), 'import_batches', ['import_type'], unique=False)

    # 2. orders
    op.create_table(
        'orders',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('import_batch_id', sa.String(length=36), nullable=False),
        sa.Column('order_id', sa.String(length=100), nullable=False),
        sa.Column('awb', sa.String(length=100), nullable=False),
        sa.Column('courier_code', sa.String(length=50), nullable=False),
        sa.Column('order_date', sa.Date(), nullable=False),
        sa.Column('shipment_status', sa.String(length=50), nullable=False),
        sa.Column('delivery_date', sa.Date(), nullable=True),
        sa.Column('cod_amount', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('matching_key', sa.String(length=150), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_orders_import_batch_id'), 'orders', ['import_batch_id'], unique=False)
    op.create_index(op.f('ix_orders_order_id'), 'orders', ['order_id'], unique=False)
    op.create_index(op.f('ix_orders_awb'), 'orders', ['awb'], unique=False)
    op.create_index(op.f('ix_orders_courier_code'), 'orders', ['courier_code'], unique=False)
    op.create_index(op.f('ix_orders_matching_key'), 'orders', ['matching_key'], unique=False)

    # 3. remittances
    op.create_table(
        'remittances',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('import_batch_id', sa.String(length=36), nullable=False),
        sa.Column('remittance_line_id', sa.String(length=100), nullable=False),
        sa.Column('remittance_reference', sa.String(length=100), nullable=False),
        sa.Column('awb', sa.String(length=100), nullable=False),
        sa.Column('courier_code', sa.String(length=50), nullable=False),
        sa.Column('remittance_date', sa.Date(), nullable=False),
        sa.Column('cod_collected', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('freight_fee', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('cod_fee', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('other_deductions', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('net_paid', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('matching_key', sa.String(length=150), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_remittances_import_batch_id'), 'remittances', ['import_batch_id'], unique=False)
    op.create_index(op.f('ix_remittances_remittance_line_id'), 'remittances', ['remittance_line_id'], unique=False)
    op.create_index(op.f('ix_remittances_awb'), 'remittances', ['awb'], unique=False)
    op.create_index(op.f('ix_remittances_courier_code'), 'remittances', ['courier_code'], unique=False)
    op.create_index(op.f('ix_remittances_matching_key'), 'remittances', ['matching_key'], unique=False)

    # 4. quarantined_rows
    op.create_table(
        'quarantined_rows',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('import_batch_id', sa.String(length=36), nullable=False),
        sa.Column('row_index', sa.Integer(), nullable=False),
        sa.Column('remittance_line_id', sa.String(length=100), nullable=True),
        sa.Column('matching_key', sa.String(length=150), nullable=True),
        sa.Column('raw_payload', sa.JSON(), nullable=False),
        sa.Column('error_code', sa.String(length=100), nullable=False),
        sa.Column('failure_reason', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_quarantined_rows_import_batch_id'), 'quarantined_rows', ['import_batch_id'], unique=False)
    op.create_index(op.f('ix_quarantined_rows_remittance_line_id'), 'quarantined_rows', ['remittance_line_id'], unique=False)
    op.create_index(op.f('ix_quarantined_rows_matching_key'), 'quarantined_rows', ['matching_key'], unique=False)
    op.create_index(op.f('ix_quarantined_rows_error_code'), 'quarantined_rows', ['error_code'], unique=False)

    # 5. reconciliation_runs
    op.create_table(
        'reconciliation_runs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('executed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('as_of_date', sa.Date(), nullable=False),
        sa.Column('parameters', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('total_orders_evaluated', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('settled_orders_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('discrepant_orders_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_expected_cod', sa.Numeric(precision=12, scale=2), nullable=False, server_default='0.00'),
        sa.Column('total_collected_cod', sa.Numeric(precision=12, scale=2), nullable=False, server_default='0.00'),
        sa.Column('total_net_discrepancy', sa.Numeric(precision=12, scale=2), nullable=False, server_default='0.00'),
        sa.Column('summary', sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )

    # 6. order_results
    op.create_table(
        'order_results',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('reconciliation_run_id', sa.String(length=36), nullable=False),
        sa.Column('order_id', sa.String(length=100), nullable=False),
        sa.Column('matching_key', sa.String(length=150), nullable=False),
        sa.Column('order_status', sa.String(length=50), nullable=False),
        sa.Column('expected_cod', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('observed_cod', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('discrepancy_amount', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('settlement_deadline', sa.Date(), nullable=True),
        sa.Column('sla_status', sa.String(length=50), nullable=False),
        sa.Column('audit_flags', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['reconciliation_run_id'], ['reconciliation_runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_order_results_reconciliation_run_id'), 'order_results', ['reconciliation_run_id'], unique=False)
    op.create_index(op.f('ix_order_results_order_id'), 'order_results', ['order_id'], unique=False)
    op.create_index(op.f('ix_order_results_matching_key'), 'order_results', ['matching_key'], unique=False)
    op.create_index(op.f('ix_order_results_order_status'), 'order_results', ['order_status'], unique=False)

    # 7. line_findings
    op.create_table(
        'line_findings',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('reconciliation_run_id', sa.String(length=36), nullable=False),
        sa.Column('matching_key', sa.String(length=150), nullable=False),
        sa.Column('remittance_line_id', sa.String(length=100), nullable=True),
        sa.Column('finding_code', sa.String(length=100), nullable=False),
        sa.Column('expected_amount', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('observed_amount', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('details', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['reconciliation_run_id'], ['reconciliation_runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_line_findings_reconciliation_run_id'), 'line_findings', ['reconciliation_run_id'], unique=False)
    op.create_index(op.f('ix_line_findings_matching_key'), 'line_findings', ['matching_key'], unique=False)
    op.create_index(op.f('ix_line_findings_remittance_line_id'), 'line_findings', ['remittance_line_id'], unique=False)
    op.create_index(op.f('ix_line_findings_finding_code'), 'line_findings', ['finding_code'], unique=False)

    # 8. audit_logs
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('entity_type', sa.String(length=50), nullable=False),
        sa.Column('entity_id', sa.String(length=100), nullable=False),
        sa.Column('action', sa.String(length=50), nullable=False),
        sa.Column('actor', sa.String(length=100), nullable=False, server_default='system'),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_logs_entity_type'), 'audit_logs', ['entity_type'], unique=False)
    op.create_index(op.f('ix_audit_logs_entity_id'), 'audit_logs', ['entity_id'], unique=False)
    op.create_index(op.f('ix_audit_logs_action'), 'audit_logs', ['action'], unique=False)


def downgrade() -> None:
    op.drop_table('audit_logs')
    op.drop_table('line_findings')
    op.drop_table('order_results')
    op.drop_table('reconciliation_runs')
    op.drop_table('quarantined_rows')
    op.drop_table('remittances')
    op.drop_table('orders')
    op.drop_table('import_batches')
