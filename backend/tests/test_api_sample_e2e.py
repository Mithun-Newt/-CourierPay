from decimal import Decimal
import json
from pathlib import Path
from fastapi.testclient import TestClient


def test_sample_dataset_full_api_e2e(client: TestClient):
    """End-to-end integration test: imports sample CSVs via API, runs reconciliation, and asserts against manifest."""
    sample_dir = Path(__file__).resolve().parent.parent.parent / "data" / "sample"
    orders_csv_path = sample_dir / "orders_sample.csv"
    remittances_csv_path = sample_dir / "remittances_sample.csv"
    manifest_path = sample_dir / "manifest.json"

    assert orders_csv_path.exists(), f"Missing {orders_csv_path}"
    assert remittances_csv_path.exists(), f"Missing {remittances_csv_path}"
    assert manifest_path.exists(), f"Missing {manifest_path}"

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    # 1. Upload orders_sample.csv
    with open(orders_csv_path, "rb") as f:
        orders_content = f.read()

    res_orders = client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders_sample.csv", orders_content, "text/csv")},
    )
    assert res_orders.status_code == 201
    orders_batch = res_orders.json()
    assert orders_batch["accepted_rows"] == manifest["metadata"]["total_orders"]

    # 2. Upload remittances_sample.csv
    with open(remittances_csv_path, "rb") as f:
        remittances_content = f.read()

    res_rem = client.post(
        "/api/v1/imports/remittances",
        files={"file": ("remittances_sample.csv", remittances_content, "text/csv")},
    )
    assert res_rem.status_code == 201
    rem_batch = res_rem.json()
    assert rem_batch["total_rows"] == manifest["metadata"]["total_remittance_rows"]

    # 3. Trigger reconciliation run with evaluation date 2026-10-15
    run_res = client.post("/api/v1/reconciliation-runs", json={"as_of_date": manifest["metadata"]["evaluation_as_of_date"]})
    assert run_res.status_code == 201
    run_data = run_res.json()
    assert run_data["status"] == "COMPLETED"
    assert run_data["total_orders_evaluated"] == manifest["metadata"]["total_orders"]
    assert Decimal(str(run_data["total_expected_cod"])) == Decimal("19250.00")
    assert Decimal(str(run_data["total_collected_cod"])) == Decimal("12650.00")
    assert Decimal(str(run_data["total_absolute_cod_variance"])) == Decimal("7900.00")
    assert Decimal(str(run_data["net_cod_gap"])) == Decimal("6600.00")

    # 4. Query exceptions
    exc_res = client.get("/api/v1/exceptions?page=1&page_size=50")
    assert exc_res.status_code == 200
    exc_data = exc_res.json()

    exception_orders_in_api = {item["order_id"]: item["order_status"] for item in exc_data["items"]}

    for scenario in manifest["scenarios"]:
        if scenario.get("order"):
            order_id = scenario["order"]["order_id"]
            exp_status = scenario["expected_order_status"]
            if exp_status not in ["SETTLED", "EXCLUDED_NON_DELIVERED", "EXCLUDED_NON_COD"]:
                assert order_id in exception_orders_in_api
                assert exception_orders_in_api[order_id] == exp_status
