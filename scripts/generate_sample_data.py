"""Deterministic synthetic data generator for CourierPay.

Generates reproducible sample orders_sample.csv, remittances_sample.csv, and manifest.json
covering all 14 standalone batch scenarios defined in docs/data-contract.md.
"""

import csv
import json
from pathlib import Path
import sys

# Ensure backend is on pythonpath
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

SEED = 42
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "sample"


def generate_sample_datasets(output_dir: Path = DEFAULT_DATA_DIR) -> tuple[Path, Path, Path]:
    """Generate deterministic orders_sample.csv, remittances_sample.csv, and manifest.json."""
    output_dir.mkdir(parents=True, exist_ok=True)

    orders_file = output_dir / "orders_sample.csv"
    remittances_file = output_dir / "remittances_sample.csv"
    manifest_file = output_dir / "manifest.json"

    # Define the 14 standalone batch scenarios from docs/data-contract.md
    # Scenarios 12 and 16 are tested separately in unit tests:
    # - Scenario 12 requires cross-import state (pre-existing committed DB record).
    # - Scenario 16 tests a whole-batch CSV header syntax abort.
    scenarios_definition = [
        {
            "scenario_id": 1,
            "name": "Normal Full Settlement Within SLA (Happy Path)",
            "order": {
                "order_id": "ORD-001",
                "awb": "AWB1001",
                "courier_code": "BLUEDART",
                "order_date": "2026-10-02",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-06",
                "cod_amount": "1500.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-001",
                        "remittance_reference": "REF-BD-101",
                        "awb": "AWB1001",
                        "courier_code": "BLUEDART",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1500.00",
                        "freight_fee": "80.00",
                        "cod_fee": "30.00",
                        "other_deductions": "0.00",
                        "net_paid": "1390.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": [],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "1500.00",
                    "disposition_reason": "Valid line matching delivered order; net arithmetic matches reported payment.",
                }
            ],
            "expected_order_status": "SETTLED",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 2,
            "name": "Multiple Partial Remittances Summing to Full Settlement",
            "order": {
                "order_id": "ORD-002",
                "awb": "AWB1002",
                "courier_code": "DELHIVERY",
                "order_date": "2026-10-01",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-05",
                "cod_amount": "2000.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-002A",
                        "remittance_reference": "REF-DH-201",
                        "awb": "AWB1002",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-08",
                        "cod_collected": "1200.00",
                        "freight_fee": "50.00",
                        "cod_fee": "25.00",
                        "other_deductions": "0.00",
                        "net_paid": "1125.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": [],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "1200.00",
                    "disposition_reason": "First partial settlement line; valid arithmetic.",
                },
                {
                    "raw_record": {
                        "remittance_line_id": "REM-002B",
                        "remittance_reference": "REF-DH-202",
                        "awb": "AWB1002",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-11",
                        "cod_collected": "800.00",
                        "freight_fee": "0.00",
                        "cod_fee": "15.00",
                        "other_deductions": "0.00",
                        "net_paid": "785.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": [],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "800.00",
                    "disposition_reason": "Second partial settlement line completing the full expected COD of 2000.00.",
                },
            ],
            "expected_order_status": "SETTLED",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 3,
            "name": "Delivered Order Awaiting Remittance Within SLA",
            "order": {
                "order_id": "ORD-003",
                "awb": "AWB1003",
                "courier_code": "EKART",
                "order_date": "2026-10-08",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-11",
                "cod_amount": "1200.00",
                "currency": "INR",
            },
            "remittances": [],
            "expected_order_status": "AWAITING_REMITTANCE",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 4,
            "name": "Delivered Order Missing Remittance Beyond SLA",
            "order": {
                "order_id": "ORD-004",
                "awb": "AWB1004",
                "courier_code": "BLUEDART",
                "order_date": "2026-10-01",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-04",
                "cod_amount": "1850.00",
                "currency": "INR",
            },
            "remittances": [],
            "expected_order_status": "MISSING_REMITTANCE",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 5,
            "name": "Delivered Order Within SLA With Partial Remittance",
            "order": {
                "order_id": "ORD-005",
                "awb": "AWB1005",
                "courier_code": "DELHIVERY",
                "order_date": "2026-10-06",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-09",
                "cod_amount": "2500.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-005",
                        "remittance_reference": "REF-DH-501",
                        "awb": "AWB1005",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-13",
                        "cod_collected": "1500.00",
                        "freight_fee": "60.00",
                        "cod_fee": "25.00",
                        "other_deductions": "0.00",
                        "net_paid": "1415.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": [],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "1500.00",
                    "disposition_reason": "Partial remittance accepted; SLA deadline has not passed.",
                }
            ],
            "expected_order_status": "PARTIALLY_SETTLED_WITHIN_SLA",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 6,
            "name": "Undercollected COD Beyond SLA",
            "order": {
                "order_id": "ORD-006",
                "awb": "AWB1006",
                "courier_code": "DELHIVERY",
                "order_date": "2026-10-02",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-05",
                "cod_amount": "3000.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-006",
                        "remittance_reference": "REF-DH-601",
                        "awb": "AWB1006",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "2500.00",
                        "freight_fee": "90.00",
                        "cod_fee": "40.00",
                        "other_deductions": "0.00",
                        "net_paid": "2370.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": [],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "2500.00",
                    "disposition_reason": "Accepted remittance; total collected is below expected COD after SLA expiry.",
                }
            ],
            "expected_order_status": "UNDERCOLLECTED_COD",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 7,
            "name": "Overcollected COD",
            "order": {
                "order_id": "ORD-007",
                "awb": "AWB1007",
                "courier_code": "EKART",
                "order_date": "2026-10-03",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-07",
                "cod_amount": "800.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-007",
                        "remittance_reference": "REF-EK-701",
                        "awb": "AWB1007",
                        "courier_code": "EKART",
                        "remittance_date": "2026-10-11",
                        "cod_collected": "950.00",
                        "freight_fee": "60.00",
                        "cod_fee": "20.00",
                        "other_deductions": "0.00",
                        "net_paid": "870.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": [],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "950.00",
                    "disposition_reason": "Accepted remittance; collected COD exceeds order expected amount.",
                }
            ],
            "expected_order_status": "OVERCOLLECTED_COD",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 8,
            "name": "Line Arithmetic Mismatch on Fully Collected Order",
            "order": {
                "order_id": "ORD-008",
                "awb": "AWB1008",
                "courier_code": "BLUEDART",
                "order_date": "2026-10-02",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-06",
                "cod_amount": "1000.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-008",
                        "remittance_reference": "REF-BD-801",
                        "awb": "AWB1008",
                        "courier_code": "BLUEDART",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1000.00",
                        "freight_fee": "70.00",
                        "cod_fee": "25.00",
                        "other_deductions": "0.00",
                        "net_paid": "950.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": ["SETTLEMENT_ARITHMETIC_MISMATCH"],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "1000.00",
                    "disposition_reason": "Accepted into observation; net payment mismatch triggers SETTLEMENT_ARITHMETIC_MISMATCH and blocks order settlement.",
                }
            ],
            "expected_order_status": "BLOCKED_BY_LINE_DISCREPANCY",
            "expected_order_blocking_reasons": [
                "Line REM-008 arithmetic mismatch: calculated net 905.00 vs reported net 950.00"
            ],
        },
        {
            "scenario_id": 9,
            "name": "Unmatched Remittance (Ghost AWB)",
            "order": None,
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-009",
                        "remittance_reference": "REF-BD-901",
                        "awb": "AWB9999",
                        "courier_code": "BLUEDART",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "600.00",
                        "freight_fee": "40.00",
                        "cod_fee": "15.00",
                        "other_deductions": "0.00",
                        "net_paid": "545.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": ["UNMATCHED_REMITTANCE"],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": False,
                    "contributed_amount": "0.00",
                    "disposition_reason": "Valid remittance line with no matching order in dataset; contributes nothing to order totals.",
                }
            ],
            "expected_order_status": None,
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 10,
            "name": "Identical Duplicate Remittance Line Identity",
            "order": {
                "order_id": "ORD-010",
                "awb": "AWB1010",
                "courier_code": "DELHIVERY",
                "order_date": "2026-10-02",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-06",
                "cod_amount": "1500.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-DUP-01",
                        "remittance_reference": "REF-DH-1001",
                        "awb": "AWB1010",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1500.00",
                        "freight_fee": "80.00",
                        "cod_fee": "30.00",
                        "other_deductions": "0.00",
                        "net_paid": "1390.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": [],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": True,
                    "contributed_amount": "1500.00",
                    "disposition_reason": "First occurrence of identical duplicate line ID; accepted into aggregation.",
                },
                {
                    "raw_record": {
                        "remittance_line_id": "REM-DUP-01",
                        "remittance_reference": "REF-DH-1001",
                        "awb": "AWB1010",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1500.00",
                        "freight_fee": "80.00",
                        "cod_fee": "30.00",
                        "other_deductions": "0.00",
                        "net_paid": "1390.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "quarantined_duplicate",
                    "expected_line_findings": ["DUPLICATE_REMITTANCE_LINE"],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": False,
                    "contributed_amount": "0.00",
                    "disposition_reason": "Second occurrence of identical duplicate line ID; quarantined to prevent double-counting.",
                },
            ],
            "expected_order_status": "SETTLED",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 11,
            "name": "Conflicting Duplicate Line IDs In Same Batch",
            "order": {
                "order_id": "ORD-011",
                "awb": "AWB1011",
                "courier_code": "DELHIVERY",
                "order_date": "2026-10-02",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-06",
                "cod_amount": "1500.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-CONF-01",
                        "remittance_reference": "REF-DH-1101",
                        "awb": "AWB1011",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1500.00",
                        "freight_fee": "80.00",
                        "cod_fee": "30.00",
                        "other_deductions": "0.00",
                        "net_paid": "1390.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "quarantined_conflict",
                    "expected_line_findings": ["CONFLICTING_DUPLICATE_ROW"],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": False,
                    "contributed_amount": "0.00",
                    "disposition_reason": "First occurrence of conflicting duplicate line ID; quarantined because batch payloads differ.",
                },
                {
                    "raw_record": {
                        "remittance_line_id": "REM-CONF-01",
                        "remittance_reference": "REF-DH-1101",
                        "awb": "AWB1011",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1200.00",
                        "freight_fee": "80.00",
                        "cod_fee": "30.00",
                        "other_deductions": "0.00",
                        "net_paid": "1090.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "quarantined_conflict",
                    "expected_line_findings": ["CONFLICTING_DUPLICATE_ROW"],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": False,
                    "contributed_amount": "0.00",
                    "disposition_reason": "Second occurrence of conflicting duplicate line ID; quarantined because batch payloads differ.",
                },
            ],
            "expected_order_status": "BLOCKED_BY_INPUT_ISSUE",
            "expected_order_blocking_reasons": [
                "Rejected or conflicting remittance row: CONFLICTING_DUPLICATE_ROW"
            ],
        },
        {
            "scenario_id": 13,
            "name": "Rejected Ingestion Row Linked to Order (Negative Fee)",
            "order": {
                "order_id": "ORD-013",
                "awb": "AWB1013",
                "courier_code": "DELHIVERY",
                "order_date": "2026-10-01",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-04",
                "cod_amount": "1200.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-013",
                        "remittance_reference": "REF-DH-1301",
                        "awb": "AWB1013",
                        "courier_code": "DELHIVERY",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1200.00",
                        "freight_fee": "-40.00",
                        "cod_fee": "20.00",
                        "other_deductions": "0.00",
                        "net_paid": "1220.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "rejected_validation",
                    "expected_line_findings": [],
                    "expected_error_codes": ["NEGATIVE_AMOUNT_ERROR"],
                    "contributes_to_cod_total": False,
                    "contributed_amount": "0.00",
                    "disposition_reason": "Rejected during row parsing due to negative freight_fee (-40.00); quarantined and contributes 0.00 to totals.",
                }
            ],
            "expected_order_status": "BLOCKED_BY_INPUT_ISSUE",
            "expected_order_blocking_reasons": [
                "Rejected or conflicting remittance row: NEGATIVE_AMOUNT_ERROR"
            ],
        },
        {
            "scenario_id": 14,
            "name": "Non-Delivered Order (RTO) With Positive Remitted COD",
            "order": {
                "order_id": "ORD-014",
                "awb": "AWB1014",
                "courier_code": "BLUEDART",
                "order_date": "2026-10-01",
                "shipment_status": "RTO",
                "delivery_date": "",
                "cod_amount": "1200.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-014",
                        "remittance_reference": "REF-BD-1401",
                        "awb": "AWB1014",
                        "courier_code": "BLUEDART",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "1200.00",
                        "freight_fee": "80.00",
                        "cod_fee": "30.00",
                        "other_deductions": "0.00",
                        "net_paid": "1090.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": ["UNEXPECTED_REMITTANCE_NON_DELIVERED"],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": False,
                    "contributed_amount": "0.00",
                    "disposition_reason": "Positive COD remitted on non-delivered RTO shipment; flagged as unexpected remittance and excluded from normal settlement evaluation.",
                }
            ],
            "expected_order_status": "EXCLUDED_NON_DELIVERED",
            "expected_order_blocking_reasons": [],
        },
        {
            "scenario_id": 15,
            "name": "Delivered Non-COD Order With Positive Remitted COD",
            "order": {
                "order_id": "ORD-015",
                "awb": "AWB1015",
                "courier_code": "EKART",
                "order_date": "2026-10-02",
                "shipment_status": "DELIVERED",
                "delivery_date": "2026-10-06",
                "cod_amount": "0.00",
                "currency": "INR",
            },
            "remittances": [
                {
                    "raw_record": {
                        "remittance_line_id": "REM-015",
                        "remittance_reference": "REF-EK-1501",
                        "awb": "AWB1015",
                        "courier_code": "EKART",
                        "remittance_date": "2026-10-10",
                        "cod_collected": "500.00",
                        "freight_fee": "50.00",
                        "cod_fee": "15.00",
                        "other_deductions": "0.00",
                        "net_paid": "435.00",
                        "currency": "INR",
                    },
                    "expected_disposition": "accepted",
                    "expected_line_findings": ["UNEXPECTED_COD_ON_NON_COD_ORDER"],
                    "expected_error_codes": [],
                    "contributes_to_cod_total": False,
                    "contributed_amount": "0.00",
                    "disposition_reason": "Positive COD remitted on non-COD order (expected COD 0.00); flagged as unexpected COD and excluded from normal settlement evaluation.",
                }
            ],
            "expected_order_status": "EXCLUDED_NON_COD",
            "expected_order_blocking_reasons": [],
        },
    ]

    # Build rows and enrich remittance entries with stable row indices and occurrence numbers
    order_rows = []
    remittance_rows = []
    remittance_manifest_entries = []

    id_occurrence_tracker: dict[str, int] = {}
    csv_row_counter = 1  # Header will be line 1, data rows start at line 2

    manifest_scenarios = []

    for sc in scenarios_definition:
        if sc["order"] is not None:
            order_rows.append(sc["order"])

        scenario_remittance_entries = []
        for rem_spec in sc["remittances"]:
            csv_row_counter += 1
            raw_rec = rem_spec["raw_record"]
            remittance_rows.append(raw_rec)

            line_id = raw_rec["remittance_line_id"]
            id_occurrence_tracker[line_id] = id_occurrence_tracker.get(line_id, 0) + 1
            occurrence_num = id_occurrence_tracker[line_id]

            entry = {
                "remittance_line_id": line_id,
                "occurrence_number": occurrence_num,
                "csv_line_number": csv_row_counter,
                "data_row_index": csv_row_counter - 1,
                "raw_record": raw_rec,
                "expected_disposition": rem_spec["expected_disposition"],
                "expected_line_findings": rem_spec["expected_line_findings"],
                "expected_error_codes": rem_spec["expected_error_codes"],
                "contributes_to_cod_total": rem_spec["contributes_to_cod_total"],
                "contributed_amount": rem_spec["contributed_amount"],
                "disposition_reason": rem_spec["disposition_reason"],
            }
            scenario_remittance_entries.append(entry)
            remittance_manifest_entries.append(entry)

        manifest_scenarios.append(
            {
                "scenario_id": sc["scenario_id"],
                "name": sc["name"],
                "order": sc["order"],
                "remittances": scenario_remittance_entries,
                "expected_order_status": sc["expected_order_status"],
                "expected_order_blocking_reasons": sc["expected_order_blocking_reasons"],
            }
        )

    # Write orders_sample.csv
    order_headers = [
        "order_id",
        "awb",
        "courier_code",
        "order_date",
        "shipment_status",
        "delivery_date",
        "cod_amount",
        "currency",
    ]
    with open(orders_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=order_headers)
        writer.writeheader()
        writer.writerows(order_rows)

    # Write remittances_sample.csv
    remittance_headers = [
        "remittance_line_id",
        "remittance_reference",
        "awb",
        "courier_code",
        "remittance_date",
        "cod_collected",
        "freight_fee",
        "cod_fee",
        "other_deductions",
        "net_paid",
        "currency",
    ]
    with open(remittances_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=remittance_headers)
        writer.writeheader()
        writer.writerows(remittance_rows)

    # Write manifest.json
    manifest_data = {
        "metadata": {
            "version": "1.1",
            "seed": SEED,
            "evaluation_as_of_date": "2026-10-15",
            "default_sla_days": 7,
            "default_tolerance": "0.01",
            "dataset_scope_note": (
                "The generated CSV dataset covers 14 standalone batch data scenarios. "
                "The complete data contract defines 16 acceptance scenarios; Scenarios 12 "
                "(cross-import conflict against an existing committed database row) and 16 "
                "(malformed whole-batch CSV header abort) are stateful/syntactic and tested "
                "separately in unit tests rather than represented as ordinary CSV rows."
            ),
            "total_contract_scenarios": 16,
            "total_csv_scenarios": len(manifest_scenarios),
            "total_orders": len(order_rows),
            "total_remittance_rows": len(remittance_rows),
        },
        "scenarios": manifest_scenarios,
        "remittance_row_manifest": remittance_manifest_entries,
    }
    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest_data, f, indent=2)

    return orders_file, remittances_file, manifest_file


if __name__ == "__main__":
    o_file, r_file, m_file = generate_sample_datasets()
    print(f"Sample data generated successfully with fixed seed {SEED}:")
    print(f"  Orders:      {o_file}")
    print(f"  Remittances: {r_file}")
    print(f"  Manifest:    {m_file}")
