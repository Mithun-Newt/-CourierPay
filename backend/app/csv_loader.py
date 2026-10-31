"""High-level CSV ingest and reconciliation runner."""

import csv
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import TextIO

from app.deduplicator import deduplicate_remittances
from app.models import (
    IngestionErrorCode,
    LineFinding,
    OrderRecord,
    QuarantinedRemittanceRow,
    ReconciliationRunSummary,
    RemittanceRecord,
)
from app.reconciler import reconcile
from app.validator import (
    ORDER_MANDATORY_HEADERS,
    REMITTANCE_MANDATORY_HEADERS,
    IngestionValidationError,
    parse_order_row,
    parse_remittance_row,
    validate_csv_headers,
)


def _get_reader(source: str | Path | StringIO | TextIO) -> tuple[csv.DictReader, list[str]]:
    """Return DictReader and raw header row."""
    if isinstance(source, Path):
        if not source.exists():
            raise FileNotFoundError(f"CSV file not found: {source}")
        f = StringIO(source.read_text(encoding="utf-8"))
    elif isinstance(source, str):
        # If string contains newlines or commas, treat directly as CSV content
        if "\n" in source or "\r" in source:
            f = StringIO(source)
        else:
            path = Path(source)
            if path.exists():
                f = StringIO(path.read_text(encoding="utf-8"))
            else:
                # If short string without newline doesn't exist, raise FileNotFoundError
                raise FileNotFoundError(f"CSV file not found: {path}")
    else:
        f = source

    first_line = f.readline()
    f.seek(0)
    if not first_line.strip():
        raise IngestionValidationError(
            "Empty CSV file; headers missing",
            code=IngestionErrorCode.MALFORMED_CSV_STRUCTURE,
        )

    header_reader = csv.reader(StringIO(first_line))
    headers = next(header_reader, [])

    reader = csv.DictReader(f)
    return reader, headers


def load_orders(source: str | Path | StringIO | TextIO) -> list[OrderRecord]:
    """Parse orders.csv, validating headers, schemas, and duplicate identities."""
    reader, headers = _get_reader(source)
    validate_csv_headers(headers, ORDER_MANDATORY_HEADERS, file_type="Orders")

    orders: list[OrderRecord] = []
    seen_order_ids: set[str] = set()
    seen_keys: set[tuple[str, str]] = set()

    for idx, row in enumerate(reader, start=2):
        order = parse_order_row(row)
        if order.order_id in seen_order_ids:
            raise IngestionValidationError(
                f"Duplicate order_id '{order.order_id}' at row {idx}",
                code=IngestionErrorCode.DUPLICATE_ORDER_IDENTITY,
            )
        if order.normalized_key in seen_keys:
            raise IngestionValidationError(
                f"Duplicate (courier_code, awb) identity {order.normalized_key} at row {idx}",
                code=IngestionErrorCode.DUPLICATE_ORDER_IDENTITY,
            )
        seen_order_ids.add(order.order_id)
        seen_keys.add(order.normalized_key)
        orders.append(order)

    return orders


def load_remittances(
    source: str | Path | StringIO | TextIO,
    committed_records: dict[str, RemittanceRecord] | None = None,
) -> tuple[list[RemittanceRecord], list[QuarantinedRemittanceRow], dict[str, list[LineFinding]]]:
    """Parse remittances.csv, performing header validation, row parsing, and deduplication.

    Returns:
        (accepted_records, quarantined_records, line_findings)
    """
    reader, headers = _get_reader(source)
    validate_csv_headers(headers, REMITTANCE_MANDATORY_HEADERS, file_type="Remittances")

    parsed_valid: list[RemittanceRecord] = []
    quarantined: list[QuarantinedRemittanceRow] = []

    for row in reader:
        record, quarantine_row = parse_remittance_row(row)
        if quarantine_row:
            quarantined.append(quarantine_row)
        elif record:
            parsed_valid.append(record)

    # Perform same-batch & cross-batch deduplication
    dedup_result = deduplicate_remittances(parsed_valid, committed_records=committed_records)

    all_quarantined = quarantined + dedup_result.quarantined_records
    return dedup_result.accepted_records, all_quarantined, dedup_result.line_findings


def execute_reconciliation(
    orders_source: str | Path | StringIO | TextIO,
    remittances_source: str | Path | StringIO | TextIO,
    as_of_date: date,
    tolerance: Decimal = Decimal("0.01"),
    sla_days: int = 7,
    committed_remittances: dict[str, RemittanceRecord] | None = None,
) -> ReconciliationRunSummary:
    """End-to-end execution: load, parse, deduplicate, match, and reconcile."""
    orders = load_orders(orders_source)
    accepted_rem, quarantined_rem, dedup_findings = load_remittances(
        remittances_source, committed_records=committed_remittances
    )
    return reconcile(
        orders=orders,
        remittances=accepted_rem,
        quarantined_remittances=quarantined_rem,
        as_of_date=as_of_date,
        tolerance=tolerance,
        sla_days=sla_days,
        existing_line_findings=dedup_findings,
    )
