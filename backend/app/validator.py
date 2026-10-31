"""CSV structural validation, hashing, and row-level parsing."""

import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
from io import StringIO
from pathlib import Path
from typing import Any

from app.models import (
    IngestionErrorCode,
    OrderRecord,
    QuarantinedRemittanceRow,
    RemittanceRecord,
    ShipmentStatus,
)
from app.normalizer import NormalizationError, normalize_identifier, normalize_matching_key


ORDER_MANDATORY_HEADERS = [
    "order_id",
    "awb",
    "courier_code",
    "order_date",
    "shipment_status",
    "delivery_date",
    "cod_amount",
    "currency",
]

REMITTANCE_MANDATORY_HEADERS = [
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


class IngestionValidationError(ValueError):
    """Raised when an ingestion validation error occurs."""

    def __init__(self, message: str, code: IngestionErrorCode):
        super().__init__(message)
        self.code = code


def compute_file_sha256(file_path: Path | str) -> str:
    """Compute cryptographic SHA-256 digest of a file for repeated-file detection."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def compute_bytes_sha256(content: bytes) -> str:
    """Compute cryptographic SHA-256 digest of a byte sequence."""
    return hashlib.sha256(content).hexdigest()


def validate_csv_headers(header_row: list[str], expected_headers: list[str], file_type: str) -> None:
    """Validate that CSV header matches mandatory columns exactly."""
    cleaned_headers = [h.strip() for h in header_row if h is not None]
    if cleaned_headers != expected_headers:
        missing = set(expected_headers) - set(cleaned_headers)
        extra = set(cleaned_headers) - set(expected_headers)
        details = []
        if missing:
            details.append(f"missing mandatory columns: {sorted(missing)}")
        if extra:
            details.append(f"unexpected extra columns: {sorted(extra)}")
        if not missing and not extra and cleaned_headers != expected_headers:
            details.append(f"incorrect column order (expected {expected_headers}, got {cleaned_headers})")
        raise IngestionValidationError(
            f"Malformed {file_type} CSV structure: {'; '.join(details)}",
            code=IngestionErrorCode.MALFORMED_CSV_STRUCTURE,
        )


def _parse_decimal(raw_val: str, field_name: str, allow_negative: bool = False) -> Decimal:
    """Parse string to Decimal with non-negativity checks."""
    trimmed = raw_val.strip() if raw_val is not None else ""
    if not trimmed:
        raise IngestionValidationError(
            f"Field '{field_name}' cannot be empty",
            code=IngestionErrorCode.INVALID_RECORD_FORMAT,
        )
    try:
        val = Decimal(trimmed)
    except (InvalidOperation, ValueError):
        raise IngestionValidationError(
            f"Field '{field_name}' must be a valid decimal amount, got '{raw_val}'",
            code=IngestionErrorCode.INVALID_RECORD_FORMAT,
        )

    if not allow_negative and val < Decimal("0.00"):
        raise IngestionValidationError(
            f"Field '{field_name}' cannot be negative ({val})",
            code=IngestionErrorCode.NEGATIVE_AMOUNT_ERROR,
        )
    return val


def _parse_date(raw_val: str, field_name: str) -> date:
    """Parse ISO 8601 YYYY-MM-DD date."""
    trimmed = raw_val.strip() if raw_val is not None else ""
    if not trimmed:
        raise IngestionValidationError(
            f"Date field '{field_name}' cannot be empty",
            code=IngestionErrorCode.INVALID_RECORD_FORMAT,
        )
    try:
        return date.fromisoformat(trimmed)
    except ValueError:
        raise IngestionValidationError(
            f"Date field '{field_name}' must be in ISO format YYYY-MM-DD, got '{raw_val}'",
            code=IngestionErrorCode.INVALID_RECORD_FORMAT,
        )


def parse_order_row(row: dict[str, str]) -> OrderRecord:
    """Parse and validate a single row from orders.csv."""
    order_id = row.get("order_id", "").strip()
    if not order_id or len(order_id) > 64:
        raise IngestionValidationError(
            "order_id must be non-empty and at most 64 characters",
            code=IngestionErrorCode.INVALID_RECORD_FORMAT,
        )

    try:
        norm_courier, norm_awb = normalize_matching_key(row.get("courier_code"), row.get("awb"))
    except NormalizationError as e:
        raise IngestionValidationError(str(e), code=e.code)

    order_date = _parse_date(row.get("order_date", ""), "order_date")

    raw_status = (row.get("shipment_status") or "").strip().upper()
    try:
        shipment_status = ShipmentStatus(raw_status)
    except ValueError:
        raise IngestionValidationError(
            f"Invalid shipment_status '{row.get('shipment_status')}'; allowed: {[s.value for s in ShipmentStatus]}",
            code=IngestionErrorCode.INVALID_RECORD_FORMAT,
        )

    raw_delivery_date = (row.get("delivery_date") or "").strip()
    if shipment_status == ShipmentStatus.DELIVERED:
        if not raw_delivery_date:
            raise IngestionValidationError(
                "delivery_date is mandatory when shipment_status is DELIVERED",
                code=IngestionErrorCode.INVALID_RECORD_FORMAT,
            )
        delivery_date = _parse_date(raw_delivery_date, "delivery_date")
        if delivery_date < order_date:
            raise IngestionValidationError(
                f"delivery_date ({delivery_date}) cannot precede order_date ({order_date})",
                code=IngestionErrorCode.INVALID_DATE_SEQUENCE_ERROR,
            )
    else:
        if raw_delivery_date:
            raise IngestionValidationError(
                f"delivery_date must be empty when shipment_status is {shipment_status.value}",
                code=IngestionErrorCode.INVALID_RECORD_FORMAT,
            )
        delivery_date = None

    cod_amount = _parse_decimal(row.get("cod_amount", ""), "cod_amount", allow_negative=False)

    currency = (row.get("currency") or "").strip()
    if currency != "INR":
        raise IngestionValidationError(
            f"Currency must strictly be 'INR', got '{currency}'",
            code=IngestionErrorCode.CURRENCY_MISMATCH_ERROR,
        )

    return OrderRecord(
        order_id=order_id,
        awb=norm_awb,
        courier_code=norm_courier,
        order_date=order_date,
        shipment_status=shipment_status,
        delivery_date=delivery_date,
        cod_amount=cod_amount,
        currency=currency,
        raw_row=dict(row),
    )


def parse_remittance_row(row: dict[str, str]) -> tuple[RemittanceRecord | None, QuarantinedRemittanceRow | None]:
    """Parse and validate a single row from remittances.csv.

    Returns:
        (RemittanceRecord, None) if completely valid, or
        (None, QuarantinedRemittanceRow) if invalid.
    """
    line_id = (row.get("remittance_line_id") or "").strip()
    ref = (row.get("remittance_reference") or "").strip()

    # Attempt to extract normalized key even if subsequent fields fail, so we can link to order
    normalized_key: tuple[str, str] | None = None
    try:
        if row.get("courier_code") and row.get("awb"):
            normalized_key = normalize_matching_key(row.get("courier_code"), row.get("awb"))
    except Exception:
        normalized_key = None

    def make_quarantine(msg: str, code: IngestionErrorCode) -> tuple[None, QuarantinedRemittanceRow]:
        return None, QuarantinedRemittanceRow(
            raw_row=dict(row),
            error_code=code.value,
            reason=msg,
            line_id=line_id or None,
            normalized_key=normalized_key,
        )

    if not line_id or len(line_id) > 64:
        return make_quarantine(
            "remittance_line_id must be non-empty and at most 64 characters",
            IngestionErrorCode.INVALID_RECORD_FORMAT,
        )

    if not ref or len(ref) > 64:
        return make_quarantine(
            "remittance_reference must be non-empty and at most 64 characters",
            IngestionErrorCode.INVALID_RECORD_FORMAT,
        )

    if not normalized_key:
        try:
            normalized_key = normalize_matching_key(row.get("courier_code"), row.get("awb"))
        except NormalizationError as e:
            return make_quarantine(str(e), e.code)

    norm_courier, norm_awb = normalized_key

    try:
        rem_date = _parse_date(row.get("remittance_date", ""), "remittance_date")
    except IngestionValidationError as e:
        return make_quarantine(str(e), e.code)

    try:
        cod_collected = _parse_decimal(row.get("cod_collected", ""), "cod_collected", allow_negative=False)
        freight_fee = _parse_decimal(row.get("freight_fee", ""), "freight_fee", allow_negative=False)
        cod_fee = _parse_decimal(row.get("cod_fee", ""), "cod_fee", allow_negative=False)
        other_deductions = _parse_decimal(row.get("other_deductions", ""), "other_deductions", allow_negative=False)
        net_paid = _parse_decimal(row.get("net_paid", ""), "net_paid", allow_negative=True)
    except IngestionValidationError as e:
        return make_quarantine(str(e), e.code)

    currency = (row.get("currency") or "").strip()
    if currency != "INR":
        return make_quarantine(
            f"Currency must strictly be 'INR', got '{currency}'",
            IngestionErrorCode.CURRENCY_MISMATCH_ERROR,
        )

    record = RemittanceRecord(
        remittance_line_id=line_id,
        remittance_reference=ref,
        awb=norm_awb,
        courier_code=norm_courier,
        remittance_date=rem_date,
        cod_collected=cod_collected,
        freight_fee=freight_fee,
        cod_fee=cod_fee,
        other_deductions=other_deductions,
        net_paid=net_paid,
        currency=currency,
        raw_row=dict(row),
    )
    return record, None
