from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    ImportBatch,
    LineFinding,
    Order,
    OrderResult,
    QuarantinedRow,
    ReconciliationRun,
    Remittance,
)


def test_orm_models_and_cascade(db_session: Session):
    # 1. Create ImportBatch
    batch = ImportBatch(
        file_hash="test_sha256_hash",
        import_type="ORDERS",
        filename="test_orders.csv",
        status="SUCCESS",
        total_rows=1,
        accepted_rows=1,
        quarantined_rows=0,
    )
    db_session.add(batch)
    db_session.flush()

    # 2. Add an Order linked to batch
    order = Order(
        import_batch_id=batch.id,
        order_id="ORD-T1",
        awb="AWB-T1",
        courier_code="BLUEDART",
        order_date=date(2026, 10, 1),
        shipment_status="DELIVERED",
        delivery_date=date(2026, 10, 3),
        cod_amount=Decimal("1200.00"),
        currency="INR",
        matching_key="BLUEDART:AWB-T1",
    )
    db_session.add(order)

    # 3. Add a QuarantinedRow linked to batch
    q_row = QuarantinedRow(
        import_batch_id=batch.id,
        row_index=2,
        matching_key="BLUEDART:AWB-T1",
        raw_payload={"order_id": "ORD-T1"},
        error_code="TEST_ERROR",
        failure_reason="Test reason",
    )
    db_session.add(q_row)

    # 4. Create ReconciliationRun and OrderResult
    run = ReconciliationRun(
        as_of_date=date(2026, 10, 10),
        status="COMPLETED",
        total_orders_evaluated=1,
        settled_orders_count=1,
        discrepant_orders_count=0,
        total_expected_cod=Decimal("1200.00"),
        total_collected_cod=Decimal("1200.00"),
        total_absolute_cod_variance=Decimal("0.00"),
        net_cod_gap=Decimal("0.00"),
    )
    db_session.add(run)
    db_session.flush()

    ord_res = OrderResult(
        reconciliation_run_id=run.id,
        order_id="ORD-T1",
        matching_key="BLUEDART:AWB-T1",
        order_status="SETTLED",
        expected_cod=Decimal("1200.00"),
        observed_cod=Decimal("1200.00"),
        discrepancy_amount=Decimal("0.00"),
        settlement_deadline=date(2026, 10, 10),
        sla_status="SETTLED",
    )
    db_session.add(ord_res)

    lf = LineFinding(
        reconciliation_run_id=run.id,
        matching_key="BLUEDART:AWB-T1",
        finding_code="TEST_FINDING",
        expected_amount=Decimal("100.00"),
        observed_amount=Decimal("100.00"),
    )
    db_session.add(lf)

    audit = AuditLog(
        entity_type="ORDER",
        entity_id=order.id,
        action="CREATED",
        actor="tester",
        details={"notes": "initial creation"},
    )
    db_session.add(audit)
    db_session.commit()

    # Verify query and relationships
    retrieved_batch = db_session.query(ImportBatch).filter(ImportBatch.id == batch.id).first()
    assert len(retrieved_batch.orders) == 1
    assert len(retrieved_batch.quarantined) == 1

    retrieved_run = db_session.query(ReconciliationRun).filter(ReconciliationRun.id == run.id).first()
    assert retrieved_run.order_results and len(retrieved_run.order_results) == 1
    assert retrieved_run.line_findings and len(retrieved_run.line_findings) == 1
    assert retrieved_run.total_absolute_cod_variance == Decimal("0.00")
    assert retrieved_run.net_cod_gap == Decimal("0.00")

    # Verify cascade deletion
    db_session.delete(retrieved_batch)
    db_session.commit()

    remaining_orders = db_session.query(Order).filter(Order.import_batch_id == batch.id).all()
    assert len(remaining_orders) == 0
    remaining_q = db_session.query(QuarantinedRow).filter(QuarantinedRow.import_batch_id == batch.id).all()
    assert len(remaining_q) == 0
