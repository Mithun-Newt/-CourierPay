import io
from fastapi.testclient import TestClient


def test_list_orders_and_filters(
    client: TestClient,
    sample_orders_csv: bytes,
    sample_remittances_csv: bytes,
):
    # Ingest and reconcile
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", io.BytesIO(sample_orders_csv), "text/csv")},
    )
    client.post(
        "/api/v1/imports/remittances",
        files={"file": ("remittances.csv", io.BytesIO(sample_remittances_csv), "text/csv")},
    )
    client.post("/api/v1/reconciliation-runs", json={"as_of_date": "2026-10-10"})

    # 1. Query all orders
    res = client.get("/api/v1/orders")
    assert res.status_code == 200
    data = res.json()
    assert data["pagination"]["total_items"] == 3
    assert len(data["items"]) == 3

    # Check that latest reconciliation result is attached
    ord_101 = next(item for item in data["items"] if item["order_id"] == "ORD-101")
    assert ord_101["latest_result"] is not None
    assert ord_101["latest_result"]["order_status"] == "SETTLED"

    # 2. Filter by courier_code
    res_bd = client.get("/api/v1/orders?courier_code=BLUEDART")
    assert res_bd.status_code == 200
    bd_data = res_bd.json()
    assert bd_data["pagination"]["total_items"] == 1
    assert bd_data["items"][0]["order_id"] == "ORD-101"

    # 3. Filter by order_id
    res_ord = client.get("/api/v1/orders?order_id=ORD-102")
    assert res_ord.status_code == 200
    assert res_ord.json()["pagination"]["total_items"] == 1

    # 4. Pagination
    res_page = client.get("/api/v1/orders?page=1&page_size=2")
    assert res_page.status_code == 200
    p_data = res_page.json()
    assert len(p_data["items"]) == 2
    assert p_data["pagination"]["page"] == 1
    assert p_data["pagination"]["page_size"] == 2
    assert p_data["pagination"]["total_pages"] == 2


def test_list_exceptions(client: TestClient):
    # Setup dataset with 1 undercollected order, 1 missing remittance beyond SLA, and 1 settled
    orders_csv = (
        "order_id,awb,courier_code,order_date,shipment_status,delivery_date,cod_amount,currency\n"
        "ORD-S,AWB-S,BLUEDART,2026-10-01,DELIVERED,2026-10-02,1000.00,INR\n"
        "ORD-U,AWB-U,BLUEDART,2026-10-01,DELIVERED,2026-10-02,1000.00,INR\n"  # undercollected
        "ORD-M,AWB-M,DELHIVERY,2026-10-01,DELIVERED,2026-10-02,1000.00,INR\n"  # missing beyond SLA
    ).encode("utf-8")

    remittances_csv = (
        "remittance_line_id,remittance_reference,awb,courier_code,remittance_date,cod_collected,freight_fee,cod_fee,other_deductions,net_paid,currency\n"
        "REM-S,REF-1,AWB-S,BLUEDART,2026-10-05,1000.00,50.00,10.00,0.00,940.00,INR\n"
        "REM-U,REF-1,AWB-U,BLUEDART,2026-10-05,800.00,50.00,10.00,0.00,740.00,INR\n"
    ).encode("utf-8")

    client.post("/api/v1/imports/orders", files={"file": ("orders.csv", io.BytesIO(orders_csv), "text/csv")})
    client.post(
        "/api/v1/imports/remittances",
        files={"file": ("remittances.csv", io.BytesIO(remittances_csv), "text/csv")},
    )

    # Reconcile as of 2026-10-15 (> 7 days after delivery 2026-10-02)
    client.post("/api/v1/reconciliation-runs", json={"as_of_date": "2026-10-15"})

    # Query exceptions
    res = client.get("/api/v1/exceptions")
    assert res.status_code == 200
    data = res.json()

    # ORD-S is SETTLED, so only ORD-U (UNDERCOLLECTED_COD) and ORD-M (MISSING_REMITTANCE) are exceptions
    assert data["pagination"]["total_items"] == 2
    exception_orders = {item["order_id"]: item["order_status"] for item in data["items"]}
    assert "ORD-U" in exception_orders
    assert exception_orders["ORD-U"] == "UNDERCOLLECTED_COD"
    assert "ORD-M" in exception_orders
    assert exception_orders["ORD-M"] == "MISSING_REMITTANCE"

    # Filter by courier_code
    res_delhivery = client.get("/api/v1/exceptions?courier_code=DELHIVERY")
    assert res_delhivery.status_code == 200
    assert res_delhivery.json()["pagination"]["total_items"] == 1
    assert res_delhivery.json()["items"][0]["order_id"] == "ORD-M"
