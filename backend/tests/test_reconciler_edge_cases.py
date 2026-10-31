"""Edge-case tests for tolerances, date boundaries, duplicate safety, and signed net amounts."""

from datetime import date
from decimal import Decimal
import pytest

from app.csv_loader import load_orders
from app.deduplicator import deduplicate_remittances
from app.models import (
    IngestionErrorCode,
    LineFinding,
    OrderRecord,
    OrderStatus,
    RemittanceRecord,
    ShipmentStatus,
)
from app.reconciler import reconcile
from app.validator import IngestionValidationError


def _make_order(delivery_date: str = "2026-10-01", cod_amount: str = "1000.00") -> OrderRecord:
    del_date = date.fromisoformat(delivery_date)
    return OrderRecord(
        order_id="ORD-EDGE-1",
        awb="AWB-EDGE-1",
        courier_code="BLUEDART",
        order_date=del_date,
        shipment_status=ShipmentStatus.DELIVERED,
        delivery_date=del_date,
        cod_amount=Decimal(cod_amount),
        currency="INR",
    )


def _make_remittance(
    collected: str = "1000.00",
    freight: str = "50.00",
    cod_fee: str = "20.00",
    deductions: str = "0.00",
    net_paid: str = "930.00",
    line_id: str = "REM-EDGE-1",
) -> RemittanceRecord:
    return RemittanceRecord(
        remittance_line_id=line_id,
        remittance_reference="REF-EDGE",
        awb="AWB-EDGE-1",
        courier_code="BLUEDART",
        remittance_date=date(2026, 10, 5),
        cod_collected=Decimal(collected),
        freight_fee=Decimal(freight),
        cod_fee=Decimal(cod_fee),
        other_deductions=Decimal(deductions),
        net_paid=Decimal(net_paid),
        currency="INR",
    )


class TestReconcilerEdgeCases:
    """Test boundary conditions and edge cases."""

    def test_tolerance_boundary_exact_match(self):
        # Default tolerance is 0.01
        order = _make_order(cod_amount="1000.00")

        # Case 1: Difference exactly 0.010 -> within tolerance
        rem1 = _make_remittance(collected="1000.01", net_paid="930.01")
        summary1 = reconcile([order], [rem1], as_of_date=date(2026, 10, 15))
        assert summary1.order_results[0].order_status == OrderStatus.SETTLED

        # Case 2: Difference 0.011 -> exceeds tolerance (OVERCOLLECTED_COD)
        rem2 = _make_remittance(collected="1000.02", net_paid="930.02")
        summary2 = reconcile([order], [rem2], as_of_date=date(2026, 10, 15))
        assert summary2.order_results[0].order_status == OrderStatus.OVERCOLLECTED_COD

    def test_sla_calendar_date_boundaries(self):
        # Delivery on 2026-10-01. Deadline is 2026-10-01 + 7 days = 2026-10-08
        order = _make_order(delivery_date="2026-10-01")

        # Day 7 (2026-10-08) is within SLA -> AWAITING_REMITTANCE
        summary_day7 = reconcile([order], [], as_of_date=date(2026, 10, 8))
        assert summary_day7.order_results[0].order_status == OrderStatus.AWAITING_REMITTANCE

        # Day 8 (2026-10-09) is overdue -> MISSING_REMITTANCE
        summary_day8 = reconcile([order], [], as_of_date=date(2026, 10, 9))
        assert summary_day8.order_results[0].order_status == OrderStatus.MISSING_REMITTANCE

    def test_multi_line_one_corrupt_arithmetic_blocks_order(self):
        order = _make_order(cod_amount="2000.00")
        line1 = _make_remittance(collected="1000.00", net_paid="930.00", line_id="REM-1")  # Valid math: 1000 - 70 = 930
        line2 = _make_remittance(collected="1000.00", net_paid="999.00", line_id="REM-2")  # Corrupt math: 1000 - 70 = 930 != 999

        summary = reconcile([order], [line1, line2], as_of_date=date(2026, 10, 15))
        res = summary.order_results[0]

        assert res.order_status == OrderStatus.BLOCKED_BY_LINE_DISCREPANCY
        assert res.total_cod_collected == Decimal("2000.00")
        assert LineFinding.SETTLEMENT_ARITHMETIC_MISMATCH in res.line_findings["REM-2"]

    def test_signed_negative_net_paid_on_deductions_exceeding_collection(self):
        # Courier bills 50.00 freight and 15.00 other deductions on 0.00 collected COD
        rem = RemittanceRecord(
            remittance_line_id="REM-NEG-1",
            remittance_reference="REF-NEG",
            awb="AWB-RTO-1",
            courier_code="BLUEDART",
            remittance_date=date(2026, 10, 5),
            cod_collected=Decimal("0.00"),
            freight_fee=Decimal("50.00"),
            cod_fee=Decimal("0.00"),
            other_deductions=Decimal("15.00"),
            net_paid=Decimal("-65.00"),
            currency="INR",
        )
        assert rem.calculated_net == Decimal("-65.00")
        assert rem.net_difference == Decimal("0.00")

    def test_duplicate_order_id_in_orders_file_raises_error(self):
        orders_csv = (
            "order_id,awb,courier_code,order_date,shipment_status,delivery_date,cod_amount,currency\n"
            "ORD-DUP,AWB-1,BLUEDART,2026-10-01,DELIVERED,2026-10-05,1000.00,INR\n"
            "ORD-DUP,AWB-2,BLUEDART,2026-10-01,DELIVERED,2026-10-05,1000.00,INR\n"
        )
        with pytest.raises(IngestionValidationError) as exc:
            load_orders(orders_csv)
        assert exc.value.code == IngestionErrorCode.DUPLICATE_ORDER_IDENTITY

    def test_duplicate_matching_key_in_orders_file_raises_error(self):
        orders_csv = (
            "order_id,awb,courier_code,order_date,shipment_status,delivery_date,cod_amount,currency\n"
            "ORD-1,AWB-DUP,BLUEDART,2026-10-01,DELIVERED,2026-10-05,1000.00,INR\n"
            "ORD-2,AWB-DUP,BLUEDART,2026-10-01,DELIVERED,2026-10-05,1000.00,INR\n"
        )
        with pytest.raises(IngestionValidationError) as exc:
            load_orders(orders_csv)
        assert exc.value.code == IngestionErrorCode.DUPLICATE_ORDER_IDENTITY

    def test_quarantined_duplicates_never_inflate_totals(self):
        order = _make_order(cod_amount="1000.00")
        rem1 = _make_remittance(collected="1000.00", net_paid="930.00", line_id="REM-REP-1")
        rem2 = _make_remittance(collected="1000.00", net_paid="930.00", line_id="REM-REP-1")
        rem3 = _make_remittance(collected="1000.00", net_paid="930.00", line_id="REM-REP-1")

        dedup = deduplicate_remittances([rem1, rem2, rem3])
        assert len(dedup.accepted_records) == 1
        assert len(dedup.quarantined_records) == 2

        summary = reconcile(
            [order],
            dedup.accepted_records,
            quarantined_remittances=dedup.quarantined_records,
            as_of_date=date(2026, 10, 15),
        )
        res = summary.order_results[0]
        # Total collected must be 1000.00, NEVER 3000.00
        assert res.total_cod_collected == Decimal("1000.00")
        assert res.order_status == OrderStatus.SETTLED
