"""Unit tests for CSV structure, hash calculation, and row parsing."""

from datetime import date
from decimal import Decimal
import tempfile
from pathlib import Path
import pytest

from app.models import IngestionErrorCode, ShipmentStatus
from app.validator import (
    ORDER_MANDATORY_HEADERS,
    REMITTANCE_MANDATORY_HEADERS,
    IngestionValidationError,
    compute_bytes_sha256,
    compute_file_sha256,
    parse_order_row,
    parse_remittance_row,
    validate_csv_headers,
)


class TestValidator:
    """Test validator module according to Sections 2, 4, 6 of data contract."""

    def test_sha256_computation(self):
        content = b"order_id,awb\nORD-1,AWB-1"
        expected_hash = compute_bytes_sha256(content)

        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(content)
            temp_path = Path(f.name)

        try:
            file_hash = compute_file_sha256(temp_path)
            assert file_hash == expected_hash
            assert len(file_hash) == 64
        finally:
            temp_path.unlink()

    def test_header_validation_success(self):
        validate_csv_headers(ORDER_MANDATORY_HEADERS, ORDER_MANDATORY_HEADERS, "Orders")
        validate_csv_headers(REMITTANCE_MANDATORY_HEADERS, REMITTANCE_MANDATORY_HEADERS, "Remittances")

    def test_header_validation_missing_columns(self):
        corrupt_headers = ["order_id", "awb", "courier_code"]
        with pytest.raises(IngestionValidationError) as exc:
            validate_csv_headers(corrupt_headers, ORDER_MANDATORY_HEADERS, "Orders")
        assert exc.value.code == IngestionErrorCode.MALFORMED_CSV_STRUCTURE
        assert "missing mandatory columns" in str(exc.value)

    def test_order_row_valid(self):
        row = {
            "order_id": "ORD-001",
            "awb": "AWB-100",
            "courier_code": "BLUEDART",
            "order_date": "2026-10-01",
            "shipment_status": "DELIVERED",
            "delivery_date": "2026-10-05",
            "cod_amount": "1500.00",
            "currency": "INR",
        }
        order = parse_order_row(row)
        assert order.order_id == "ORD-001"
        assert order.awb == "AWB-100"
        assert order.courier_code == "BLUEDART"
        assert order.order_date == date(2026, 10, 1)
        assert order.delivery_date == date(2026, 10, 5)
        assert order.cod_amount == Decimal("1500.00")
        assert order.currency == "INR"

    def test_order_row_delivery_date_precedes_order_date(self):
        row = {
            "order_id": "ORD-001",
            "awb": "AWB-100",
            "courier_code": "BLUEDART",
            "order_date": "2026-10-10",
            "shipment_status": "DELIVERED",
            "delivery_date": "2026-10-05",
            "cod_amount": "1500.00",
            "currency": "INR",
        }
        with pytest.raises(IngestionValidationError) as exc:
            parse_order_row(row)
        assert exc.value.code == IngestionErrorCode.INVALID_DATE_SEQUENCE_ERROR

    def test_order_row_non_delivered_with_delivery_date(self):
        row = {
            "order_id": "ORD-001",
            "awb": "AWB-100",
            "courier_code": "BLUEDART",
            "order_date": "2026-10-01",
            "shipment_status": "IN_TRANSIT",
            "delivery_date": "2026-10-05",
            "cod_amount": "1500.00",
            "currency": "INR",
        }
        with pytest.raises(IngestionValidationError) as exc:
            parse_order_row(row)
        assert exc.value.code == IngestionErrorCode.INVALID_RECORD_FORMAT

    def test_order_row_negative_cod_amount(self):
        row = {
            "order_id": "ORD-001",
            "awb": "AWB-100",
            "courier_code": "BLUEDART",
            "order_date": "2026-10-01",
            "shipment_status": "DELIVERED",
            "delivery_date": "2026-10-05",
            "cod_amount": "-50.00",
            "currency": "INR",
        }
        with pytest.raises(IngestionValidationError) as exc:
            parse_order_row(row)
        assert exc.value.code == IngestionErrorCode.NEGATIVE_AMOUNT_ERROR

    def test_order_row_currency_mismatch(self):
        row = {
            "order_id": "ORD-001",
            "awb": "AWB-100",
            "courier_code": "BLUEDART",
            "order_date": "2026-10-01",
            "shipment_status": "DELIVERED",
            "delivery_date": "2026-10-05",
            "cod_amount": "100.00",
            "currency": "USD",
        }
        with pytest.raises(IngestionValidationError) as exc:
            parse_order_row(row)
        assert exc.value.code == IngestionErrorCode.CURRENCY_MISMATCH_ERROR

    def test_remittance_row_valid(self):
        row = {
            "remittance_line_id": "REM-001",
            "remittance_reference": "REF-001",
            "awb": "AWB-100",
            "courier_code": "BLUEDART",
            "remittance_date": "2026-10-10",
            "cod_collected": "1500.00",
            "freight_fee": "80.00",
            "cod_fee": "30.00",
            "other_deductions": "10.00",
            "net_paid": "1380.00",
            "currency": "INR",
        }
        record, quarantine = parse_remittance_row(row)
        assert quarantine is None
        assert record is not None
        assert record.remittance_line_id == "REM-001"
        assert record.calculated_net == Decimal("1380.00")
        assert record.net_difference == Decimal("0.00")

    def test_remittance_row_negative_fee_quarantines_and_preserves_key(self):
        row = {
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
        }
        record, quarantine = parse_remittance_row(row)
        assert record is None
        assert quarantine is not None
        assert quarantine.error_code == IngestionErrorCode.NEGATIVE_AMOUNT_ERROR.value
        assert quarantine.normalized_key == ("DELHIVERY", "AWB1013")
        assert quarantine.line_id == "REM-013"

    def test_remittance_row_currency_mismatch(self):
        row = {
            "remittance_line_id": "REM-001",
            "remittance_reference": "REF-001",
            "awb": "AWB-100",
            "courier_code": "BLUEDART",
            "remittance_date": "2026-10-10",
            "cod_collected": "1500.00",
            "freight_fee": "80.00",
            "cod_fee": "30.00",
            "other_deductions": "0.00",
            "net_paid": "1390.00",
            "currency": "EUR",
        }
        record, quarantine = parse_remittance_row(row)
        assert record is None
        assert quarantine is not None
        assert quarantine.error_code == IngestionErrorCode.CURRENCY_MISMATCH_ERROR.value
