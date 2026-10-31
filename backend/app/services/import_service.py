import csv
import io
from typing import Any
from sqlalchemy.orm import Session

from app.db.models import ImportBatch, Order, Remittance, QuarantinedRow, AuditLog
from app.models import (
    IngestionErrorCode,
    RemittanceRecord,
)
from app.validator import (
    ORDER_MANDATORY_HEADERS,
    REMITTANCE_MANDATORY_HEADERS,
    IngestionValidationError,
    compute_bytes_sha256,
    parse_order_row,
    parse_remittance_row,
    validate_csv_headers,
)
from app.deduplicator import deduplicate_remittances


class DuplicateFileError(Exception):
    def __init__(self, batch_id: str, file_hash: str):
        super().__init__(f"File with hash {file_hash} already imported in batch {batch_id}")
        self.batch_id = batch_id
        self.file_hash = file_hash


class MalformedHeaderError(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def import_orders_csv(db: Session, filename: str, content: bytes) -> ImportBatch:
    """Processes, validates, and stages orders from CSV content."""
    file_hash = compute_bytes_sha256(content)

    # 1. SHA-256 duplicate file check
    existing = db.query(ImportBatch).filter(ImportBatch.file_hash == file_hash).first()
    if existing:
        raise DuplicateFileError(existing.id, file_hash)

    # 2. Parse text and headers
    text = content.decode("utf-8-sig")
    csv_file = io.StringIO(text)
    reader = csv.DictReader(csv_file)

    try:
        validate_csv_headers(reader.fieldnames or [], ORDER_MANDATORY_HEADERS, "orders")
    except IngestionValidationError as e:
        raise MalformedHeaderError(str(e))

    # 3. Create initial ImportBatch
    batch = ImportBatch(
        file_hash=file_hash,
        import_type="ORDERS",
        filename=filename,
        status="PROCESSING",
        total_rows=0,
        accepted_rows=0,
        quarantined_rows=0,
        rejected_rows=0,
    )
    db.add(batch)
    db.flush()

    total_rows = 0
    accepted_rows = 0
    quarantined_rows = 0

    seen_order_ids: set[str] = set()
    seen_matching_keys: set[str] = set()

    # Pre-fetch existing order_ids and matching_keys from DB
    existing_orders = db.query(Order.order_id, Order.matching_key).all()
    committed_order_ids = {o[0] for o in existing_orders}
    committed_matching_keys = {o[1] for o in existing_orders}

    # Reset reader
    csv_file.seek(0)
    reader = csv.DictReader(csv_file)

    for row_index, row in enumerate(reader, start=2):
        total_rows += 1
        try:
            order_rec = parse_order_row(row)
            norm_key_str = f"{order_rec.courier_code}:{order_rec.awb}"

            # Check for duplicate order_id
            if order_rec.order_id in seen_order_ids or order_rec.order_id in committed_order_ids:
                q_row = QuarantinedRow(
                    import_batch_id=batch.id,
                    row_index=row_index,
                    matching_key=norm_key_str,
                    raw_payload=row,
                    error_code=IngestionErrorCode.DUPLICATE_ORDER_IDENTITY.value,
                    failure_reason=f"Duplicate order_id '{order_rec.order_id}'",
                )
                db.add(q_row)
                quarantined_rows += 1
                continue

            # Check for duplicate matching_key
            if norm_key_str in seen_matching_keys or norm_key_str in committed_matching_keys:
                q_row = QuarantinedRow(
                    import_batch_id=batch.id,
                    row_index=row_index,
                    matching_key=norm_key_str,
                    raw_payload=row,
                    error_code=IngestionErrorCode.DUPLICATE_ORDER_IDENTITY.value,
                    failure_reason=f"Duplicate matching key '{norm_key_str}'",
                )
                db.add(q_row)
                quarantined_rows += 1
                continue

            # Valid and unique
            seen_order_ids.add(order_rec.order_id)
            seen_matching_keys.add(norm_key_str)

            order_entity = Order(
                import_batch_id=batch.id,
                order_id=order_rec.order_id,
                awb=order_rec.awb,
                courier_code=order_rec.courier_code,
                order_date=order_rec.order_date,
                shipment_status=order_rec.shipment_status.value,
                delivery_date=order_rec.delivery_date,
                cod_amount=order_rec.cod_amount,
                currency=order_rec.currency,
                matching_key=norm_key_str,
            )
            db.add(order_entity)
            accepted_rows += 1

        except IngestionValidationError as e:
            # Extract key if possible
            courier = (row.get("courier_code") or "").strip().upper()
            awb = (row.get("awb") or "").strip().upper()
            key_str = f"{courier}:{awb}" if courier and awb else None

            q_row = QuarantinedRow(
                import_batch_id=batch.id,
                row_index=row_index,
                matching_key=key_str,
                raw_payload=row,
                error_code=e.code.value,
                failure_reason=str(e),
            )
            db.add(q_row)
            quarantined_rows += 1

    # 4. Finalize batch status and counts
    batch.total_rows = total_rows
    batch.accepted_rows = accepted_rows
    batch.quarantined_rows = quarantined_rows
    batch.rejected_rows = quarantined_rows

    if quarantined_rows == 0 and accepted_rows > 0:
        batch.status = "SUCCESS"
    elif accepted_rows > 0:
        batch.status = "PARTIAL_SUCCESS"
    else:
        batch.status = "FAILED"

    batch.summary = {
        "total_rows": total_rows,
        "accepted_rows": accepted_rows,
        "quarantined_rows": quarantined_rows,
    }

    # 5. Append-only AuditLog
    audit_log = AuditLog(
        entity_type="IMPORT_BATCH",
        entity_id=batch.id,
        action="ORDERS_IMPORTED",
        details={
            "filename": filename,
            "status": batch.status,
            "total_rows": total_rows,
            "accepted_rows": accepted_rows,
            "quarantined_rows": quarantined_rows,
        },
    )
    db.add(audit_log)

    db.commit()
    db.refresh(batch)
    return batch


def import_remittances_csv(db: Session, filename: str, content: bytes) -> ImportBatch:
    """Processes, validates, deduplicates, and stages remittances from CSV content."""
    file_hash = compute_bytes_sha256(content)

    # 1. SHA-256 duplicate file check
    existing = db.query(ImportBatch).filter(ImportBatch.file_hash == file_hash).first()
    if existing:
        raise DuplicateFileError(existing.id, file_hash)

    # 2. Parse text and headers
    text = content.decode("utf-8-sig")
    csv_file = io.StringIO(text)
    reader = csv.DictReader(csv_file)

    try:
        validate_csv_headers(reader.fieldnames or [], REMITTANCE_MANDATORY_HEADERS, "remittances")
    except IngestionValidationError as e:
        raise MalformedHeaderError(str(e))

    # 3. Create initial ImportBatch
    batch = ImportBatch(
        file_hash=file_hash,
        import_type="REMITTANCES",
        filename=filename,
        status="PROCESSING",
        total_rows=0,
        accepted_rows=0,
        quarantined_rows=0,
        rejected_rows=0,
    )
    db.add(batch)
    db.flush()

    total_rows = 0
    candidate_records: list[RemittanceRecord] = []
    row_index_by_record: dict[int, int] = {}  # id(record) -> row_index

    # Reset reader
    csv_file.seek(0)
    reader = csv.DictReader(csv_file)

    for row_index, row in enumerate(reader, start=2):
        total_rows += 1
        valid_rec, q_row = parse_remittance_row(row)
        if q_row:
            matching_key_str = (
                f"{q_row.normalized_key[0]}:{q_row.normalized_key[1]}"
                if q_row.normalized_key
                else None
            )
            entity_q = QuarantinedRow(
                import_batch_id=batch.id,
                row_index=row_index,
                remittance_line_id=q_row.line_id,
                matching_key=matching_key_str,
                raw_payload=row,
                error_code=q_row.error_code,
                failure_reason=q_row.reason,
            )
            db.add(entity_q)
        else:
            assert valid_rec is not None
            candidate_records.append(valid_rec)
            row_index_by_record[id(valid_rec)] = row_index

    # 4. Fetch committed DB remittances for cross-batch duplicate detection
    committed_db_remittances = db.query(Remittance).all()
    committed_records_map: dict[str, RemittanceRecord] = {}
    for r in committed_db_remittances:
        # Convert ORM entity to domain RemittanceRecord
        committed_records_map[r.remittance_line_id] = RemittanceRecord(
            remittance_line_id=r.remittance_line_id,
            remittance_reference=r.remittance_reference,
            awb=r.awb,
            courier_code=r.courier_code,
            remittance_date=r.remittance_date,
            cod_collected=r.cod_collected,
            freight_fee=r.freight_fee,
            cod_fee=r.cod_fee,
            other_deductions=r.other_deductions,
            net_paid=r.net_paid,
            currency=r.currency,
        )

    # 5. Apply deterministic deduplication
    dedupe_res = deduplicate_remittances(
        candidate_records, committed_records=committed_records_map
    )

    # Stage accepted records
    accepted_rows = 0
    for rec in dedupe_res.accepted_records:
        norm_key_str = f"{rec.courier_code}:{rec.awb}"
        rem_entity = Remittance(
            import_batch_id=batch.id,
            remittance_line_id=rec.remittance_line_id,
            remittance_reference=rec.remittance_reference,
            awb=rec.awb,
            courier_code=rec.courier_code,
            remittance_date=rec.remittance_date,
            cod_collected=rec.cod_collected,
            freight_fee=rec.freight_fee,
            cod_fee=rec.cod_fee,
            other_deductions=rec.other_deductions,
            net_paid=rec.net_paid,
            currency=rec.currency,
            matching_key=norm_key_str,
        )
        db.add(rem_entity)
        accepted_rows += 1

    # Stage quarantined records from deduplication
    for q in dedupe_res.quarantined_records:
        rec_id = id(q.parsed_record) if q.parsed_record else None
        row_idx = row_index_by_record.get(rec_id, 0) if rec_id else 0
        norm_key_str = (
            f"{q.normalized_key[0]}:{q.normalized_key[1]}" if q.normalized_key else None
        )
        entity_q = QuarantinedRow(
            import_batch_id=batch.id,
            row_index=row_idx,
            remittance_line_id=q.line_id,
            matching_key=norm_key_str,
            raw_payload=q.raw_row,
            error_code=q.error_code,
            failure_reason=q.reason,
        )
        db.add(entity_q)

    # 6. Count total quarantined rows in this batch
    quarantined_rows = total_rows - accepted_rows

    batch.total_rows = total_rows
    batch.accepted_rows = accepted_rows
    batch.quarantined_rows = quarantined_rows
    batch.rejected_rows = quarantined_rows

    if quarantined_rows == 0 and accepted_rows > 0:
        batch.status = "SUCCESS"
    elif accepted_rows > 0:
        batch.status = "PARTIAL_SUCCESS"
    else:
        batch.status = "FAILED"

    batch.summary = {
        "total_rows": total_rows,
        "accepted_rows": accepted_rows,
        "quarantined_rows": quarantined_rows,
    }

    # 7. Append-only AuditLog
    audit_log = AuditLog(
        entity_type="IMPORT_BATCH",
        entity_id=batch.id,
        action="REMITTANCES_IMPORTED",
        details={
            "filename": filename,
            "status": batch.status,
            "total_rows": total_rows,
            "accepted_rows": accepted_rows,
            "quarantined_rows": quarantined_rows,
        },
    )
    db.add(audit_log)

    db.commit()
    db.refresh(batch)
    return batch
