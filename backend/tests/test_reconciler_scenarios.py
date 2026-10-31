"""Automated tests validating all 16 acceptance test scenarios from docs/data-contract.md."""

from datetime import date
from decimal import Decimal
import pytest

from app.csv_loader import execute_reconciliation, load_orders, load_remittances
from app.deduplicator import deduplicate_remittances
from app.models import (
    IngestionErrorCode,
    LineFinding,
    OrderRecord,
    OrderStatus,
    QuarantinedRemittanceRow,
    RemittanceRecord,
    ShipmentStatus,
)
from app.reconciler import reconcile
from app.validator import IngestionValidationError


GLOBAL_AS_OF_DATE = date(2026, 10, 15)
GLOBAL_TOLERANCE = Decimal("0.01")
GLOBAL_SLA_DAYS = 7


def _order(
    order_id: str,
    awb: str,
    courier_code: str,
    order_date: str,
    shipment_status: ShipmentStatus,
    delivery_date: str | None,
    cod_amount: str,
    currency: str = "INR",
) -> OrderRecord:
    return OrderRecord(
        order_id=order_id,
        awb=awb,
        courier_code=courier_code,
        order_date=date.fromisoformat(order_date),
        shipment_status=shipment_status,
        delivery_date=date.fromisoformat(delivery_date) if delivery_date else None,
        cod_amount=Decimal(cod_amount),
        currency=currency,
    )


def _remittance(
    line_id: str,
    ref: str,
    awb: str,
    courier_code: str,
    rem_date: str,
    collected: str,
    freight: str,
    cod_fee: str,
    deductions: str,
    net_paid: str,
    currency: str = "INR",
) -> RemittanceRecord:
    return RemittanceRecord(
        remittance_line_id=line_id,
        remittance_reference=ref,
        awb=awb,
        courier_code=courier_code,
        remittance_date=date.fromisoformat(rem_date),
        cod_collected=Decimal(collected),
        freight_fee=Decimal(freight),
        cod_fee=Decimal(cod_fee),
        other_deductions=Decimal(deductions),
        net_paid=Decimal(net_paid),
        currency=currency,
    )


class TestReconcilerScenarios:
    """Explicit tests for Scenarios 1 to 16 in Section 7 of docs/data-contract.md."""

    def test_scenario_01_normal_full_settlement(self):
        order = _order("ORD-001", "AWB1001", "BLUEDART", "2026-10-02", ShipmentStatus.DELIVERED, "2026-10-06", "1500.00")
        rem = _remittance("REM-001", "REF-BD-101", "AWB1001", "BLUEDART", "2026-10-10", "1500.00", "80.00", "30.00", "0.00", "1390.00")

        summary = reconcile([order], [rem], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.SETTLED
        assert res.expected_cod == Decimal("1500.00")
        assert res.total_cod_collected == Decimal("1500.00")
        assert res.cod_difference == Decimal("0.00")
        assert res.line_findings.get("REM-001") == []

    def test_scenario_02_multiple_partial_remittances(self):
        order = _order("ORD-002", "AWB1002", "DELHIVERY", "2026-10-01", ShipmentStatus.DELIVERED, "2026-10-05", "2000.00")
        rem_a = _remittance("REM-002A", "REF-DH-201", "AWB1002", "DELHIVERY", "2026-10-08", "1200.00", "50.00", "25.00", "0.00", "1125.00")
        rem_b = _remittance("REM-002B", "REF-DH-202", "AWB1002", "DELHIVERY", "2026-10-11", "800.00", "0.00", "15.00", "0.00", "785.00")

        summary = reconcile([order], [rem_a, rem_b], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.SETTLED
        assert res.total_cod_collected == Decimal("2000.00")
        assert len(res.accepted_lines) == 2

    def test_scenario_03_delivered_order_awaiting_remittance_within_sla(self):
        order = _order("ORD-003", "AWB1003", "EKART", "2026-10-08", ShipmentStatus.DELIVERED, "2026-10-11", "1200.00")

        summary = reconcile([order], [], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.AWAITING_REMITTANCE
        assert res.total_cod_collected == Decimal("0.00")

    def test_scenario_04_delivered_order_missing_remittance_beyond_sla(self):
        order = _order("ORD-004", "AWB1004", "BLUEDART", "2026-10-01", ShipmentStatus.DELIVERED, "2026-10-04", "1850.00")

        summary = reconcile([order], [], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.MISSING_REMITTANCE
        assert res.total_cod_collected == Decimal("0.00")

    def test_scenario_05_delivered_order_within_sla_with_partial_remittance(self):
        order = _order("ORD-005", "AWB1005", "DELHIVERY", "2026-10-06", ShipmentStatus.DELIVERED, "2026-10-09", "2500.00")
        rem = _remittance("REM-005", "REF-DH-501", "AWB1005", "DELHIVERY", "2026-10-13", "1500.00", "60.00", "25.00", "0.00", "1415.00")

        summary = reconcile([order], [rem], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.PARTIALLY_SETTLED_WITHIN_SLA
        assert res.total_cod_collected == Decimal("1500.00")
        assert res.cod_difference == Decimal("-1000.00")

    def test_scenario_06_undercollected_cod_beyond_sla(self):
        order = _order("ORD-006", "AWB1006", "DELHIVERY", "2026-10-02", ShipmentStatus.DELIVERED, "2026-10-05", "3000.00")
        rem = _remittance("REM-006", "REF-DH-601", "AWB1006", "DELHIVERY", "2026-10-10", "2500.00", "90.00", "40.00", "0.00", "2370.00")

        summary = reconcile([order], [rem], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.UNDERCOLLECTED_COD
        assert res.total_cod_collected == Decimal("2500.00")
        assert res.cod_difference == Decimal("-500.00")

    def test_scenario_07_overcollected_cod(self):
        order = _order("ORD-007", "AWB1007", "EKART", "2026-10-03", ShipmentStatus.DELIVERED, "2026-10-07", "800.00")
        rem = _remittance("REM-007", "REF-EK-701", "AWB1007", "EKART", "2026-10-11", "950.00", "60.00", "20.00", "0.00", "870.00")

        summary = reconcile([order], [rem], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.OVERCOLLECTED_COD
        assert res.total_cod_collected == Decimal("950.00")
        assert res.cod_difference == Decimal("150.00")

    def test_scenario_08_line_arithmetic_mismatch_blocks_order(self):
        order = _order("ORD-008", "AWB1008", "BLUEDART", "2026-10-02", ShipmentStatus.DELIVERED, "2026-10-06", "1000.00")
        # Net paid 950.00 reported, but calculated net is 1000 - 70 - 25 = 905.00 (difference 45.00)
        rem = _remittance("REM-008", "REF-BD-801", "AWB1008", "BLUEDART", "2026-10-10", "1000.00", "70.00", "25.00", "0.00", "950.00")

        summary = reconcile([order], [rem], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.BLOCKED_BY_LINE_DISCREPANCY
        assert LineFinding.SETTLEMENT_ARITHMETIC_MISMATCH in res.line_findings["REM-008"]
        assert res.total_cod_collected == Decimal("1000.00")  # Observed, but blocked!
        assert len(res.blocking_reasons) > 0

    def test_scenario_09_unmatched_remittance_ghost_awb(self):
        # Remittance for AWB9999 has no matching order
        rem = _remittance("REM-009", "REF-BD-901", "AWB9999", "BLUEDART", "2026-10-10", "600.00", "40.00", "15.00", "0.00", "545.00")

        summary = reconcile([], [rem], as_of_date=GLOBAL_AS_OF_DATE)

        assert len(summary.order_results) == 0
        assert len(summary.unmatched_remittances) == 1
        assert summary.unmatched_remittances[0].remittance_line_id == "REM-009"
        assert LineFinding.UNMATCHED_REMITTANCE in summary.unmatched_findings["REM-009"]

    def test_scenario_10_identical_duplicate_remittance_line(self):
        order = _order("ORD-010", "AWB1010", "DELHIVERY", "2026-10-02", ShipmentStatus.DELIVERED, "2026-10-06", "1500.00")
        rem1 = _remittance("REM-DUP-01", "REF-DH-1001", "AWB1010", "DELHIVERY", "2026-10-10", "1500.00", "80.00", "30.00", "0.00", "1390.00")
        rem2 = _remittance("REM-DUP-01", "REF-DH-1001", "AWB1010", "DELHIVERY", "2026-10-10", "1500.00", "80.00", "30.00", "0.00", "1390.00")

        dedup = deduplicate_remittances([rem1, rem2])
        summary = reconcile(
            [order],
            dedup.accepted_records,
            quarantined_remittances=dedup.quarantined_records,
            as_of_date=GLOBAL_AS_OF_DATE,
            existing_line_findings=dedup.line_findings,
        )
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.SETTLED
        assert res.total_cod_collected == Decimal("1500.00")  # Not 3000.00!
        assert len(dedup.quarantined_records) == 1
        assert dedup.quarantined_records[0].error_code == LineFinding.DUPLICATE_REMITTANCE_LINE.value

    def test_scenario_11_conflicting_duplicate_line_ids_same_batch(self):
        order = _order("ORD-011", "AWB1011", "DELHIVERY", "2026-10-02", ShipmentStatus.DELIVERED, "2026-10-06", "1500.00")
        rem1 = _remittance("REM-CONF-01", "REF-DH-1101", "AWB1011", "DELHIVERY", "2026-10-10", "1500.00", "80.00", "30.00", "0.00", "1390.00")
        rem2 = _remittance("REM-CONF-01", "REF-DH-1101", "AWB1011", "DELHIVERY", "2026-10-10", "1200.00", "80.00", "30.00", "0.00", "1090.00")

        dedup = deduplicate_remittances([rem1, rem2])
        summary = reconcile(
            [order],
            dedup.accepted_records,
            quarantined_remittances=dedup.quarantined_records,
            as_of_date=GLOBAL_AS_OF_DATE,
            existing_line_findings=dedup.line_findings,
        )
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.BLOCKED_BY_INPUT_ISSUE
        assert len(dedup.accepted_records) == 0  # Both quarantined!
        assert res.total_cod_collected == Decimal("0.00")

    def test_scenario_12_conflicting_duplicate_against_committed_db(self):
        order = _order("ORD-012", "AWB1012", "EKART", "2026-10-02", ShipmentStatus.DELIVERED, "2026-10-06", "1000.00")
        committed_rem = _remittance("REM-HIST-01", "REF-EK-1201", "AWB1012", "EKART", "2026-10-09", "1000.00", "60.00", "20.00", "0.00", "920.00")
        incoming_rem = _remittance("REM-HIST-01", "REF-EK-1201", "AWB1012", "EKART", "2026-10-09", "800.00", "60.00", "20.00", "0.00", "720.00")

        dedup = deduplicate_remittances([incoming_rem], committed_records={"REM-HIST-01": committed_rem})
        # Simulate reconciling with committed record + incoming quarantined conflict
        summary = reconcile(
            [order],
            [committed_rem],  # committed remains accepted
            quarantined_remittances=dedup.quarantined_records,  # incoming quarantined
            as_of_date=GLOBAL_AS_OF_DATE,
            existing_line_findings=dedup.line_findings,
        )
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.BLOCKED_BY_INPUT_ISSUE
        assert res.total_cod_collected == Decimal("1000.00")  # Observed, but blocked

    def test_scenario_13_rejected_ingestion_row_linked_to_order(self):
        order = _order("ORD-013", "AWB1013", "DELHIVERY", "2026-10-01", ShipmentStatus.DELIVERED, "2026-10-04", "1200.00")
        quarantined_row = QuarantinedRemittanceRow(
            raw_row={"remittance_line_id": "REM-013", "awb": "AWB1013", "courier_code": "DELHIVERY", "freight_fee": "-40.00"},
            error_code=IngestionErrorCode.NEGATIVE_AMOUNT_ERROR.value,
            reason="Field 'freight_fee' cannot be negative (-40.00)",
            line_id="REM-013",
            normalized_key=("DELHIVERY", "AWB1013"),
        )

        summary = reconcile([order], [], quarantined_remittances=[quarantined_row], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        # Crucial check: Order must NOT be reported as MISSING_REMITTANCE!
        assert res.order_status == OrderStatus.BLOCKED_BY_INPUT_ISSUE
        assert res.order_status != OrderStatus.MISSING_REMITTANCE

    def test_scenario_14_non_delivered_rto_with_positive_remittance(self):
        order = _order("ORD-014", "AWB1014", "BLUEDART", "2026-10-01", ShipmentStatus.RTO, None, "1200.00")
        rem = _remittance("REM-014", "REF-BD-1401", "AWB1014", "BLUEDART", "2026-10-10", "1200.00", "80.00", "30.00", "0.00", "1090.00")

        summary = reconcile([order], [rem], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.EXCLUDED_NON_DELIVERED
        assert LineFinding.UNEXPECTED_REMITTANCE_NON_DELIVERED in res.line_findings["REM-014"]

    def test_scenario_15_delivered_non_cod_with_positive_remittance(self):
        order = _order("ORD-015", "AWB1015", "EKART", "2026-10-02", ShipmentStatus.DELIVERED, "2026-10-06", "0.00")
        rem = _remittance("REM-015", "REF-EK-1501", "AWB1015", "EKART", "2026-10-10", "500.00", "50.00", "15.00", "0.00", "435.00")

        summary = reconcile([order], [rem], as_of_date=GLOBAL_AS_OF_DATE)
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.EXCLUDED_NON_COD
        assert LineFinding.UNEXPECTED_COD_ON_NON_COD_ORDER in res.line_findings["REM-015"]

    def test_scenario_16_malformed_csv_header_aborts_batch(self):
        corrupt_remittances_csv = "remittance_id,awb,amt,fee\n1,AWB-1,100,10"
        with pytest.raises(IngestionValidationError) as exc:
            load_remittances(corrupt_remittances_csv)
        assert exc.value.code == IngestionErrorCode.MALFORMED_CSV_STRUCTURE
