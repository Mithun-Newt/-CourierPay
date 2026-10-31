import io
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import AuditLog, LineFinding, OrderResult, ReconciliationRun


def test_reconciliation_run_execution(
    client: TestClient,
    sample_orders_csv: bytes,
    sample_remittances_csv: bytes,
    db_session: Session,
):
    # 1. Ingest orders and remittances
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", io.BytesIO(sample_orders_csv), "text/csv")},
    )
    client.post(
        "/api/v1/imports/remittances",
        files={"file": ("remittances.csv", io.BytesIO(sample_remittances_csv), "text/csv")},
    )

    # 2. Trigger reconciliation run with explicit as_of_date
    payload = {"as_of_date": "2026-10-10"}
    res = client.post("/api/v1/reconciliation-runs", json=payload)
    assert res.status_code == 201
    data = res.json()

    assert data["status"] == "COMPLETED"
    assert data["as_of_date"] == "2026-10-10"
    assert data["total_orders_evaluated"] == 3
    # ORD-101 (1500) settled with REM-101 (1500) -> SETTLED
    # ORD-102 (850.50) settled with REM-102 (850.50) -> SETTLED
    # ORD-103 (1200) IN_TRANSIT -> EXCLUDED_NON_DELIVERED
    assert data["settled_orders_count"] == 2
    assert Decimal(str(data["total_expected_cod"])) == Decimal("3550.50")
    assert Decimal(str(data["total_collected_cod"])) == Decimal("2350.50")
    assert Decimal(str(data["total_absolute_cod_variance"])) == Decimal("1200.00")
    assert Decimal(str(data["net_cod_gap"])) == Decimal("1200.00")

    run_id = data["run_id"]

    # 3. Verify database persistence
    run = db_session.query(ReconciliationRun).filter(ReconciliationRun.id == run_id).first()
    assert run is not None
    assert run.settled_orders_count == 2
    assert run.total_absolute_cod_variance == Decimal("1200.00")
    assert run.net_cod_gap == Decimal("1200.00")

    order_results = db_session.query(OrderResult).filter(OrderResult.reconciliation_run_id == run_id).all()
    assert len(order_results) == 3

    ord_statuses = {ores.order_id: ores.order_status for ores in order_results}
    assert ord_statuses["ORD-101"] == "SETTLED"
    assert ord_statuses["ORD-102"] == "SETTLED"
    assert ord_statuses["ORD-103"] == "EXCLUDED_NON_DELIVERED"

    # Verify audit log
    audit = db_session.query(AuditLog).filter(AuditLog.entity_id == run_id).first()
    assert audit is not None
    assert audit.action == "RUN_COMPLETED"


def test_get_reconciliation_run_detail(
    client: TestClient,
    sample_orders_csv: bytes,
    sample_remittances_csv: bytes,
):
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", io.BytesIO(sample_orders_csv), "text/csv")},
    )
    client.post(
        "/api/v1/imports/remittances",
        files={"file": ("remittances.csv", io.BytesIO(sample_remittances_csv), "text/csv")},
    )
    run_res = client.post("/api/v1/reconciliation-runs", json={"as_of_date": "2026-10-10"})
    run_id = run_res.json()["run_id"]

    get_res = client.get(f"/api/v1/reconciliation-runs/{run_id}")
    assert get_res.status_code == 200
    detail = get_res.json()
    assert detail["run_id"] == run_id
    assert Decimal(str(detail["total_absolute_cod_variance"])) == Decimal("1200.00")
    assert Decimal(str(detail["net_cod_gap"])) == Decimal("1200.00")
    assert detail["order_status_counts"]["SETTLED"] == 2
    assert detail["order_status_counts"]["EXCLUDED_NON_DELIVERED"] == 1


def test_get_reconciliation_run_not_found(client: TestClient):
    res = client.get("/api/v1/reconciliation-runs/non-existent-run")
    assert res.status_code == 404
