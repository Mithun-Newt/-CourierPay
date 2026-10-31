"""Unit tests for same-batch and cross-import duplicate handling."""

from datetime import date
from decimal import Decimal
import pytest

from app.deduplicator import deduplicate_remittances
from app.models import LineFinding, RemittanceRecord


def _make_remittance(
    line_id: str,
    ref: str = "REF-1",
    awb: str = "AWB-1",
    courier: str = "DELHIVERY",
    collected: str = "1500.00",
    freight: str = "80.00",
    cod_fee: str = "30.00",
    deductions: str = "0.00",
    net_paid: str = "1390.00",
) -> RemittanceRecord:
    return RemittanceRecord(
        remittance_line_id=line_id,
        remittance_reference=ref,
        awb=awb,
        courier_code=courier,
        remittance_date=date(2026, 10, 10),
        cod_collected=Decimal(collected),
        freight_fee=Decimal(freight),
        cod_fee=Decimal(cod_fee),
        other_deductions=Decimal(deductions),
        net_paid=Decimal(net_paid),
        currency="INR",
    )


class TestDeduplicator:
    """Test deduplicator according to Section 4.2 of data contract."""

    def test_single_unique_record(self):
        rec = _make_remittance("REM-001")
        result = deduplicate_remittances([rec])
        assert len(result.accepted_records) == 1
        assert len(result.quarantined_records) == 0
        assert len(result.line_findings) == 0

    def test_identical_duplicates_in_same_batch(self):
        # Scenario 10
        rec1 = _make_remittance("REM-DUP-01")
        rec2 = _make_remittance("REM-DUP-01")  # Identical payload
        result = deduplicate_remittances([rec1, rec2])

        assert len(result.accepted_records) == 1
        assert result.accepted_records[0] == rec1

        assert len(result.quarantined_records) == 1
        assert result.quarantined_records[0].error_code == LineFinding.DUPLICATE_REMITTANCE_LINE.value
        assert result.line_findings["REM-DUP-01"] == [LineFinding.DUPLICATE_REMITTANCE_LINE]

    def test_conflicting_duplicates_in_same_batch(self):
        # Scenario 11: same ID but different collected amount
        rec1 = _make_remittance("REM-CONF-01", collected="1500.00", net_paid="1390.00")
        rec2 = _make_remittance("REM-CONF-01", collected="1200.00", net_paid="1090.00")

        result = deduplicate_remittances([rec1, rec2])
        # Both must be quarantined; neither accepted!
        assert len(result.accepted_records) == 0
        assert len(result.quarantined_records) == 2
        for q in result.quarantined_records:
            assert q.error_code == LineFinding.CONFLICTING_DUPLICATE_ROW.value
        assert LineFinding.CONFLICTING_DUPLICATE_ROW in result.line_findings["REM-CONF-01"]

    def test_identical_duplicate_against_committed_db(self):
        committed_rec = _make_remittance("REM-HIST-01")
        incoming_rec = _make_remittance("REM-HIST-01")

        result = deduplicate_remittances([incoming_rec], committed_records={"REM-HIST-01": committed_rec})
        assert len(result.accepted_records) == 0
        assert len(result.quarantined_records) == 1
        assert result.quarantined_records[0].error_code == LineFinding.DUPLICATE_REMITTANCE_LINE.value

    def test_conflicting_duplicate_against_committed_db(self):
        # Scenario 12
        committed_rec = _make_remittance("REM-HIST-01", collected="1000.00", net_paid="920.00")
        incoming_rec = _make_remittance("REM-HIST-01", collected="800.00", net_paid="720.00")

        result = deduplicate_remittances([incoming_rec], committed_records={"REM-HIST-01": committed_rec})
        assert len(result.accepted_records) == 0
        assert len(result.quarantined_records) == 1
        assert result.quarantined_records[0].error_code == LineFinding.CONFLICTING_DUPLICATE_ROW.value
