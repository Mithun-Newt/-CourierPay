from datetime import date
from decimal import Decimal
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.models import ImportBatch, Order, ReconciliationRun, Remittance
from app.services.reconciliation_service import run_reconciliation


def test_shortfall_and_surplus_produces_expected_variance_and_gap(db_session: Session):
    """Prove:
    - Absolute variance adds undercollections and overcollections without netting them.
    - Net COD gap is the signed difference between aggregate expected and collected COD.
    - A combination of a ₹1,000 shortfall and ₹150 surplus produces ₹1,150 absolute variance and ₹850 net gap.
    """
    # 1. Setup batch
    batch = ImportBatch(
        file_hash="dummy_hash_metric_test_1",
        import_type="ORDERS",
        filename="test_orders.csv",
        status="SUCCESS",
        total_rows=3,
        accepted_rows=3,
    )
    db_session.add(batch)
    db_session.flush()

    rem_batch = ImportBatch(
        file_hash="dummy_hash_metric_test_2",
        import_type="REMITTANCES",
        filename="test_remittances.csv",
        status="SUCCESS",
        total_rows=3,
        accepted_rows=3,
    )
    db_session.add(rem_batch)
    db_session.flush()

    # Order 1: Expected 2,500.00, Remitted 1,500.00 -> Shortfall = 1,000.00
    db_session.add(
        Order(
            import_batch_id=batch.id,
            order_id="ORD-M-001",
            matching_key="DELHIVERY:AWB-M-001",
            courier_code="DELHIVERY",
            awb="AWB-M-001",
            order_date=date(2026, 10, 1),
            shipment_status="DELIVERED",
            delivery_date=date(2026, 10, 3),
            cod_amount=Decimal("2500.00"),
            currency="INR",
        )
    )
    db_session.add(
        Remittance(
            import_batch_id=rem_batch.id,
            remittance_line_id="REM-M-001",
            remittance_reference="REF-M-001",
            matching_key="DELHIVERY:AWB-M-001",
            courier_code="DELHIVERY",
            awb="AWB-M-001",
            remittance_date=date(2026, 10, 5),
            cod_collected=Decimal("1500.00"),
            freight_fee=Decimal("100.00"),
            cod_fee=Decimal("50.00"),
            other_deductions=Decimal("0.00"),
            net_paid=Decimal("1350.00"),
            currency="INR",
        )
    )

    # Order 2: Expected 800.00, Remitted 950.00 -> Surplus = 150.00
    db_session.add(
        Order(
            import_batch_id=batch.id,
            order_id="ORD-M-002",
            matching_key="DELHIVERY:AWB-M-002",
            courier_code="DELHIVERY",
            awb="AWB-M-002",
            order_date=date(2026, 10, 1),
            shipment_status="DELIVERED",
            delivery_date=date(2026, 10, 3),
            cod_amount=Decimal("800.00"),
            currency="INR",
        )
    )
    db_session.add(
        Remittance(
            import_batch_id=rem_batch.id,
            remittance_line_id="REM-M-002",
            remittance_reference="REF-M-002",
            matching_key="DELHIVERY:AWB-M-002",
            courier_code="DELHIVERY",
            awb="AWB-M-002",
            remittance_date=date(2026, 10, 5),
            cod_collected=Decimal("950.00"),
            freight_fee=Decimal("50.00"),
            cod_fee=Decimal("20.00"),
            other_deductions=Decimal("0.00"),
            net_paid=Decimal("880.00"),
            currency="INR",
        )
    )

    # Order 3: Expected 1,500.00, Remitted 1,500.00 -> Difference = 0.00
    db_session.add(
        Order(
            import_batch_id=batch.id,
            order_id="ORD-M-003",
            matching_key="BLUEDART:AWB-M-003",
            courier_code="BLUEDART",
            awb="AWB-M-003",
            order_date=date(2026, 10, 1),
            shipment_status="DELIVERED",
            delivery_date=date(2026, 10, 3),
            cod_amount=Decimal("1500.00"),
            currency="INR",
        )
    )
    db_session.add(
        Remittance(
            import_batch_id=rem_batch.id,
            remittance_line_id="REM-M-003",
            remittance_reference="REF-M-003",
            matching_key="BLUEDART:AWB-M-003",
            courier_code="BLUEDART",
            awb="AWB-M-003",
            remittance_date=date(2026, 10, 5),
            cod_collected=Decimal("1500.00"),
            freight_fee=Decimal("60.00"),
            cod_fee=Decimal("30.00"),
            other_deductions=Decimal("0.00"),
            net_paid=Decimal("1410.00"),
            currency="INR",
        )
    )
    db_session.commit()

    # 2. Run reconciliation
    run = run_reconciliation(db=db_session, as_of_date=date(2026, 10, 15))

    # Total Expected = 2500 + 800 + 1500 = 4800.00
    assert run.total_expected_cod == Decimal("4800.00")
    # Total Collected = 1500 + 950 + 1500 = 3950.00
    assert run.total_collected_cod == Decimal("3950.00")

    # Absolute Variance: |1500 - 2500| + |950 - 800| + |1500 - 1500| = 1000 + 150 + 0 = 1150.00
    assert run.total_absolute_cod_variance == Decimal("1150.00")

    # Net COD Gap: 4800.00 - 3950.00 = 850.00 (Shortfall of 1000 minus surplus of 150 = 850.00)
    assert run.net_cod_gap == Decimal("850.00")


def test_net_cod_gap_signed_behavior(db_session: Session):
    """Prove signed behavior:
    - Positive net_cod_gap when Expected > Collected (net shortfall).
    - Negative net_cod_gap when Collected > Expected (net surplus).
    """
    batch = ImportBatch(
        file_hash="dummy_hash_signed_test",
        import_type="ORDERS",
        filename="test_orders.csv",
        status="SUCCESS",
        total_rows=1,
        accepted_rows=1,
    )
    rem_batch = ImportBatch(
        file_hash="dummy_hash_signed_rem",
        import_type="REMITTANCES",
        filename="test_rem.csv",
        status="SUCCESS",
        total_rows=1,
        accepted_rows=1,
    )
    db_session.add_all([batch, rem_batch])
    db_session.flush()

    # Net Surplus scenario: Expected 1000, Collected 1300
    db_session.add(
        Order(
            import_batch_id=batch.id,
            order_id="ORD-SURPLUS-1",
            matching_key="EKART:AWB-S1",
            courier_code="EKART",
            awb="AWB-S1",
            order_date=date(2026, 10, 1),
            shipment_status="DELIVERED",
            delivery_date=date(2026, 10, 3),
            cod_amount=Decimal("1000.00"),
            currency="INR",
        )
    )
    db_session.add(
        Remittance(
            import_batch_id=rem_batch.id,
            remittance_line_id="REM-S1",
            remittance_reference="REF-S1",
            matching_key="EKART:AWB-S1",
            courier_code="EKART",
            awb="AWB-S1",
            remittance_date=date(2026, 10, 5),
            cod_collected=Decimal("1300.00"),
            freight_fee=Decimal("70.00"),
            cod_fee=Decimal("30.00"),
            other_deductions=Decimal("0.00"),
            net_paid=Decimal("1200.00"),
            currency="INR",
        )
    )
    db_session.commit()

    run = run_reconciliation(db=db_session, as_of_date=date(2026, 10, 15))
    assert run.total_expected_cod == Decimal("1000.00")
    assert run.total_collected_cod == Decimal("1300.00")
    # Signed net COD gap: 1000 - 1300 = -300.00 (negative indicates surplus)
    assert run.net_cod_gap == Decimal("-300.00")
    # Absolute variance remains positive: 300.00
    assert run.total_absolute_cod_variance == Decimal("300.00")


def test_migration_backfill_logic(db_session: Session):
    """Prove that the migration backfill formula (total_expected_cod - total_collected_cod)
    accurately sets net_cod_gap across all types of historical runs.
    """
    # Create mock historical runs with unbackfilled (default 0) net_cod_gap
    run_under = ReconciliationRun(
        as_of_date=date(2026, 10, 10),
        status="COMPLETED",
        total_orders_evaluated=1,
        settled_orders_count=0,
        discrepant_orders_count=1,
        total_expected_cod=Decimal("2000.00"),
        total_collected_cod=Decimal("1200.00"),
        total_absolute_cod_variance=Decimal("800.00"),
        net_cod_gap=Decimal("0.00"),  # Simulated pre-migration state
    )
    run_over = ReconciliationRun(
        as_of_date=date(2026, 10, 10),
        status="COMPLETED",
        total_orders_evaluated=1,
        settled_orders_count=0,
        discrepant_orders_count=1,
        total_expected_cod=Decimal("1000.00"),
        total_collected_cod=Decimal("1500.00"),
        total_absolute_cod_variance=Decimal("500.00"),
        net_cod_gap=Decimal("0.00"),  # Simulated pre-migration state
    )
    run_settled = ReconciliationRun(
        as_of_date=date(2026, 10, 10),
        status="COMPLETED",
        total_orders_evaluated=1,
        settled_orders_count=1,
        discrepant_orders_count=0,
        total_expected_cod=Decimal("1500.00"),
        total_collected_cod=Decimal("1500.00"),
        total_absolute_cod_variance=Decimal("0.00"),
        net_cod_gap=Decimal("0.00"),  # Simulated pre-migration state
    )
    db_session.add_all([run_under, run_over, run_settled])
    db_session.commit()

    # Execute the exact migration SQL statement
    db_session.execute(
        text("UPDATE reconciliation_runs SET net_cod_gap = total_expected_cod - total_collected_cod")
    )
    db_session.commit()

    # Verify backfilled values
    db_session.refresh(run_under)
    db_session.refresh(run_over)
    db_session.refresh(run_settled)

    assert run_under.net_cod_gap == Decimal("800.00")
    assert run_under.total_absolute_cod_variance == Decimal("800.00")

    assert run_over.net_cod_gap == Decimal("-500.00")
    assert run_over.total_absolute_cod_variance == Decimal("500.00")

    assert run_settled.net_cod_gap == Decimal("0.00")
    assert run_settled.total_absolute_cod_variance == Decimal("0.00")


def test_api_responses_expose_canonical_metric_names(
    client: TestClient,
    sample_orders_csv: bytes,
    sample_remittances_csv: bytes,
):
    """Prove that API responses expose total_absolute_cod_variance and net_cod_gap,
    and do NOT expose the stale total_net_discrepancy field.
    """
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", sample_orders_csv, "text/csv")},
    )
    client.post(
        "/api/v1/imports/remittances",
        files={"file": ("remittances.csv", sample_remittances_csv, "text/csv")},
    )

    # 1. POST /api/v1/reconciliation-runs
    run_res = client.post("/api/v1/reconciliation-runs", json={"as_of_date": "2026-10-10"})
    assert run_res.status_code == 201
    run_json = run_res.json()

    assert "total_absolute_cod_variance" in run_json
    assert "net_cod_gap" in run_json
    assert "total_net_discrepancy" not in run_json

    assert Decimal(str(run_json["total_absolute_cod_variance"])) == Decimal("1200.00")
    assert Decimal(str(run_json["net_cod_gap"])) == Decimal("1200.00")

    # 2. GET /api/v1/reconciliation-runs/{id}
    run_id = run_json["run_id"]
    get_res = client.get(f"/api/v1/reconciliation-runs/{run_id}")
    assert get_res.status_code == 200
    get_json = get_res.json()

    assert "total_absolute_cod_variance" in get_json
    assert "net_cod_gap" in get_json
    assert "total_net_discrepancy" not in get_json

    assert Decimal(str(get_json["total_absolute_cod_variance"])) == Decimal("1200.00")
    assert Decimal(str(get_json["net_cod_gap"])) == Decimal("1200.00")


def test_n8n_workflow_reads_correct_properties():
    """Prove that the n8n runner workflow exports the canonical metrics and has no stale properties."""
    workflow_path = Path(__file__).resolve().parent.parent.parent / "n8n" / "workflows" / "02_reconciliation_runner.json"
    assert workflow_path.exists(), f"Workflow file not found: {workflow_path}"

    with open(workflow_path, "r", encoding="utf-8") as f:
        workflow_data = json.load(f)

    # Convert entire JSON to string to verify zero occurrences of total_net_discrepancy
    workflow_str = json.dumps(workflow_data)
    assert "total_net_discrepancy" not in workflow_str
    assert "net_discrepancy" not in workflow_str

    # Locate "Format Success Summary" node
    nodes = workflow_data.get("nodes", [])
    success_node = next((n for n in nodes if n.get("name") == "Format Success Summary"), None)
    assert success_node is not None, "Format Success Summary node not found in workflow"

    assignments = success_node["parameters"]["assignments"]["assignments"]
    assignment_map = {a["name"]: a["value"] for a in assignments}

    assert "absolute_cod_variance" in assignment_map
    assert assignment_map["absolute_cod_variance"] == "={{ $json.total_absolute_cod_variance }}"

    assert "net_cod_gap" in assignment_map
    assert assignment_map["net_cod_gap"] == "={{ $json.net_cod_gap }}"


def test_alembic_upgrade_and_downgrade_cycle(tmp_path: Path):
    """Prove that Alembic migration 0002 executes cleanly on upgrade and downgrade,
    renaming the variance column and correctly backfilling net_cod_gap.
    """
    import os
    from alembic.config import Config
    from alembic import command
    import sqlalchemy as sa

    test_db_path = tmp_path / "alembic_test.db"
    test_db_url = f"sqlite:///{test_db_path}"

    backend_dir = Path(__file__).resolve().parent.parent
    alembic_ini = backend_dir / "alembic.ini"

    old_env = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = test_db_url

    try:
        alembic_cfg = Config(str(alembic_ini))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", test_db_url)

        # 1. Apply initial schema
        command.upgrade(alembic_cfg, "0001_initial_schema")

        # 2. Insert mock row under 0001 schema
        test_engine = sa.create_engine(test_db_url)
        with test_engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO reconciliation_runs (
                    id, executed_at, as_of_date, status,
                    total_orders_evaluated, settled_orders_count, discrepant_orders_count,
                    total_expected_cod, total_collected_cod, total_net_discrepancy
                ) VALUES (
                    'run-alembic-test', '2026-10-26 12:00:00', '2026-10-26', 'COMPLETED',
                    14, 4, 8,
                    20250.00, 13650.00, 7900.00
                )
                """)
            )

        # 3. Upgrade to 0002_summary_metrics
        command.upgrade(alembic_cfg, "head")

        with test_engine.begin() as conn:
            # Verify alembic_version has the new revision and respects VARCHAR(32) limit
            version = conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
            assert version == "0002_summary_metrics"
            assert len(version) <= 32

            row = conn.execute(
                sa.text("SELECT total_expected_cod, total_collected_cod, total_absolute_cod_variance, net_cod_gap FROM reconciliation_runs WHERE id = 'run-alembic-test'")
            ).fetchone()
            assert row[0] == 20250.00
            assert row[1] == 13650.00
            assert row[2] == 7900.00
            assert row[3] == 6600.00

        # 4. Downgrade back to 0001
        command.downgrade(alembic_cfg, "0001_initial_schema")

        with test_engine.begin() as conn:
            row = conn.execute(
                sa.text("SELECT total_expected_cod, total_collected_cod, total_net_discrepancy FROM reconciliation_runs WHERE id = 'run-alembic-test'")
            ).fetchone()
            assert row[0] == 20250.00
            assert row[1] == 13650.00
            assert row[2] == 7900.00

        test_engine.dispose()
    finally:
        if old_env is not None:
            os.environ["ALEMBIC_DATABASE_URL"] = old_env
        else:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
