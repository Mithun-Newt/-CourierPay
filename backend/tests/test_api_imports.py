import io
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import AuditLog, ImportBatch, Order, QuarantinedRow, Remittance


def test_import_orders_success(client: TestClient, sample_orders_csv: bytes, db_session: Session):
    response = client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", io.BytesIO(sample_orders_csv), "text/csv")},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "SUCCESS"
    assert data["total_rows"] == 3
    assert data["accepted_rows"] == 3
    assert data["quarantined_rows"] == 0

    # Verify database persistence
    batch_id = data["batch_id"]
    orders = db_session.query(Order).filter(Order.import_batch_id == batch_id).all()
    assert len(orders) == 3

    # Check audit log
    audit = db_session.query(AuditLog).filter(AuditLog.entity_id == batch_id).first()
    assert audit is not None
    assert audit.action == "ORDERS_IMPORTED"


def test_import_orders_duplicate_file_conflict(client: TestClient, sample_orders_csv: bytes):
    # First upload succeeds
    res1 = client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", io.BytesIO(sample_orders_csv), "text/csv")},
    )
    assert res1.status_code == 201

    # Second identical upload returns 409 Conflict
    res2 = client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders_copy.csv", io.BytesIO(sample_orders_csv), "text/csv")},
    )
    assert res2.status_code == 409
    assert "already imported in batch" in res2.json()["detail"]


def test_import_orders_malformed_headers(client: TestClient):
    bad_csv = b"order_id,awb,invalid_column\nORD-1,AWB-1,XYZ\n"
    res = client.post(
        "/api/v1/imports/orders",
        files={"file": ("bad.csv", io.BytesIO(bad_csv), "text/csv")},
    )
    assert res.status_code == 400
    assert "Malformed orders CSV structure" in res.json()["detail"]


def test_import_orders_partial_quarantine(client: TestClient, db_session: Session):
    # CSV with 1 valid row, 1 duplicate order_id, 1 missing delivery_date for DELIVERED
    mixed_csv = (
        "order_id,awb,courier_code,order_date,shipment_status,delivery_date,cod_amount,currency\n"
        "ORD-1,AWB-1,BLUEDART,2026-10-01,DELIVERED,2026-10-03,500.00,INR\n"
        "ORD-1,AWB-2,BLUEDART,2026-10-01,DELIVERED,2026-10-03,500.00,INR\n"  # duplicate order_id
        "ORD-3,AWB-3,BLUEDART,2026-10-01,DELIVERED,,500.00,INR\n"  # missing delivery date
    ).encode("utf-8")

    res = client.post(
        "/api/v1/imports/orders",
        files={"file": ("mixed.csv", io.BytesIO(mixed_csv), "text/csv")},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "PARTIAL_SUCCESS"
    assert data["total_rows"] == 3
    assert data["accepted_rows"] == 1
    assert data["quarantined_rows"] == 2

    # Check quarantined rows in DB
    q_rows = db_session.query(QuarantinedRow).filter(QuarantinedRow.import_batch_id == data["batch_id"]).all()
    assert len(q_rows) == 2


def test_import_remittances_success(client: TestClient, sample_remittances_csv: bytes, db_session: Session):
    res = client.post(
        "/api/v1/imports/remittances",
        files={"file": ("remittances.csv", io.BytesIO(sample_remittances_csv), "text/csv")},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "SUCCESS"
    assert data["total_rows"] == 2
    assert data["accepted_rows"] == 2
    assert data["quarantined_rows"] == 0

    rems = db_session.query(Remittance).filter(Remittance.import_batch_id == data["batch_id"]).all()
    assert len(rems) == 2


def test_import_remittances_same_batch_identical_duplicates(client: TestClient, db_session: Session):
    # Two identical rows with same line ID and payload
    csv_content = (
        "remittance_line_id,remittance_reference,awb,courier_code,remittance_date,cod_collected,freight_fee,cod_fee,other_deductions,net_paid,currency\n"
        "REM-1,REF-1,AWB-1,BLUEDART,2026-10-05,1000.00,50.00,10.00,0.00,940.00,INR\n"
        "REM-1,REF-1,AWB-1,BLUEDART,2026-10-05,1000.00,50.00,10.00,0.00,940.00,INR\n"
    ).encode("utf-8")

    res = client.post(
        "/api/v1/imports/remittances",
        files={"file": ("identical.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "PARTIAL_SUCCESS"
    assert data["total_rows"] == 2
    assert data["accepted_rows"] == 1
    assert data["quarantined_rows"] == 1

    q_row = db_session.query(QuarantinedRow).filter(QuarantinedRow.import_batch_id == data["batch_id"]).first()
    assert q_row is not None
    assert q_row.error_code == "DUPLICATE_REMITTANCE_LINE"


def test_import_remittances_same_batch_conflicting_duplicates(client: TestClient, db_session: Session):
    # Two conflicting rows with same line ID but different amounts
    csv_content = (
        "remittance_line_id,remittance_reference,awb,courier_code,remittance_date,cod_collected,freight_fee,cod_fee,other_deductions,net_paid,currency\n"
        "REM-1,REF-1,AWB-1,BLUEDART,2026-10-05,1000.00,50.00,10.00,0.00,940.00,INR\n"
        "REM-1,REF-1,AWB-1,BLUEDART,2026-10-05,1200.00,50.00,10.00,0.00,1140.00,INR\n"
    ).encode("utf-8")

    res = client.post(
        "/api/v1/imports/remittances",
        files={"file": ("conflicting.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "FAILED"
    assert data["total_rows"] == 2
    assert data["accepted_rows"] == 0
    assert data["quarantined_rows"] == 2

    q_rows = db_session.query(QuarantinedRow).filter(QuarantinedRow.import_batch_id == data["batch_id"]).all()
    assert len(q_rows) == 2
    for q in q_rows:
        assert q.error_code == "CONFLICTING_DUPLICATE_ROW"


def test_import_remittances_cross_batch_duplicates(client: TestClient, db_session: Session):
    # Batch 1: ingest REM-1
    csv_1 = (
        "remittance_line_id,remittance_reference,awb,courier_code,remittance_date,cod_collected,freight_fee,cod_fee,other_deductions,net_paid,currency\n"
        "REM-1,REF-1,AWB-1,BLUEDART,2026-10-05,1000.00,50.00,10.00,0.00,940.00,INR\n"
    ).encode("utf-8")
    res1 = client.post(
        "/api/v1/imports/remittances",
        files={"file": ("batch1.csv", io.BytesIO(csv_1), "text/csv")},
    )
    assert res1.status_code == 201
    assert res1.json()["accepted_rows"] == 1

    # Batch 2: upload identical REM-1 in a different file
    csv_2 = (
        "remittance_line_id,remittance_reference,awb,courier_code,remittance_date,cod_collected,freight_fee,cod_fee,other_deductions,net_paid,currency\n"
        "# different header comment to change sha256\n"
        "REM-1,REF-1,AWB-1,BLUEDART,2026-10-05,1000.00,50.00,10.00,0.00,940.00,INR\n"
    ).replace("# different header comment to change sha256\n", "").strip()
    # To make different sha256, add a second valid line
    csv_2_content = (
        "remittance_line_id,remittance_reference,awb,courier_code,remittance_date,cod_collected,freight_fee,cod_fee,other_deductions,net_paid,currency\n"
        "REM-1,REF-1,AWB-1,BLUEDART,2026-10-05,1000.00,50.00,10.00,0.00,940.00,INR\n"
        "REM-2,REF-2,AWB-2,BLUEDART,2026-10-05,500.00,40.00,10.00,0.00,450.00,INR\n"
    ).encode("utf-8")

    res2 = client.post(
        "/api/v1/imports/remittances",
        files={"file": ("batch2.csv", io.BytesIO(csv_2_content), "text/csv")},
    )
    assert res2.status_code == 201
    data2 = res2.json()
    assert data2["total_rows"] == 2
    assert data2["accepted_rows"] == 1  # REM-2 accepted
    assert data2["quarantined_rows"] == 1  # REM-1 quarantined

    q_row = db_session.query(QuarantinedRow).filter(QuarantinedRow.import_batch_id == data2["batch_id"]).first()
    assert q_row is not None
    assert q_row.error_code == "DUPLICATE_REMITTANCE_LINE"


def test_get_import_batch_detail(client: TestClient, sample_orders_csv: bytes):
    res = client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", io.BytesIO(sample_orders_csv), "text/csv")},
    )
    batch_id = res.json()["batch_id"]

    get_res = client.get(f"/api/v1/imports/{batch_id}")
    assert get_res.status_code == 200
    b_data = get_res.json()
    assert b_data["batch_id"] == batch_id
    assert b_data["filename"] == "orders.csv"
    assert b_data["total_rows"] == 3


def test_get_import_batch_not_found(client: TestClient):
    res = client.get("/api/v1/imports/non-existent-batch-id")
    assert res.status_code == 404
