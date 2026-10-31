"""Duplicate detection and idempotency safety for CourierPay."""

from dataclasses import dataclass, field
from app.models import (
    LineFinding,
    QuarantinedRemittanceRow,
    RemittanceRecord,
)


@dataclass
class DeduplicationResult:
    """Outcome of duplicate processing on a batch of remittance records."""
    accepted_records: list[RemittanceRecord] = field(default_factory=list)
    quarantined_records: list[QuarantinedRemittanceRow] = field(default_factory=list)
    line_findings: dict[str, list[LineFinding]] = field(default_factory=dict)


def deduplicate_remittances(
    incoming_records: list[RemittanceRecord],
    committed_records: dict[str, RemittanceRecord] | None = None,
) -> DeduplicationResult:
    """Apply deterministic 3-way duplicate resolution to incoming remittance records.

    Rules from Section 4.2:
    1. Identical duplicates: Ingest 1st copy, quarantine 2nd+ copies as DUPLICATE_REMITTANCE_LINE.
    2. Conflicting duplicates in same batch: Quarantine ALL instances as CONFLICTING_DUPLICATE_ROW.
    3. Conflicting duplicates vs committed DB: Preserve committed DB row, quarantine incoming as CONFLICTING_DUPLICATE_ROW.
    """
    committed = committed_records or {}
    result = DeduplicationResult()

    # Group incoming records by remittance_line_id while preserving input order
    grouped: dict[str, list[RemittanceRecord]] = {}
    for rec in incoming_records:
        grouped.setdefault(rec.remittance_line_id, []).append(rec)

    for line_id, records in grouped.items():
        if line_id in committed:
            committed_rec = committed[line_id]
            for rec in records:
                if rec.normalized_payload == committed_rec.normalized_payload:
                    # Identical duplicate against committed DB
                    result.quarantined_records.append(
                        QuarantinedRemittanceRow(
                            raw_row=rec.raw_row,
                            error_code=LineFinding.DUPLICATE_REMITTANCE_LINE.value,
                            reason=f"Line {line_id} is an identical duplicate of committed record",
                            line_id=line_id,
                            normalized_key=rec.normalized_key,
                            parsed_record=rec,
                        )
                    )
                    result.line_findings.setdefault(line_id, []).append(LineFinding.DUPLICATE_REMITTANCE_LINE)
                else:
                    # Conflicting duplicate against committed DB
                    result.quarantined_records.append(
                        QuarantinedRemittanceRow(
                            raw_row=rec.raw_row,
                            error_code=LineFinding.CONFLICTING_DUPLICATE_ROW.value,
                            reason=f"Line {line_id} conflicts with existing committed record",
                            line_id=line_id,
                            normalized_key=rec.normalized_key,
                            parsed_record=rec,
                        )
                    )
                    result.line_findings.setdefault(line_id, []).append(LineFinding.CONFLICTING_DUPLICATE_ROW)
        else:
            if len(records) == 1:
                # Unique row
                result.accepted_records.append(records[0])
            else:
                # Multiple occurrences within the same batch
                first_payload = records[0].normalized_payload
                all_identical = all(r.normalized_payload == first_payload for r in records)

                if all_identical:
                    # Identical duplicates: accept 1st, quarantine 2nd+
                    result.accepted_records.append(records[0])
                    for duplicate_rec in records[1:]:
                        result.quarantined_records.append(
                            QuarantinedRemittanceRow(
                                raw_row=duplicate_rec.raw_row,
                                error_code=LineFinding.DUPLICATE_REMITTANCE_LINE.value,
                                reason=f"Duplicate line {line_id} with identical payload in same batch",
                                line_id=line_id,
                                normalized_key=duplicate_rec.normalized_key,
                                parsed_record=duplicate_rec,
                            )
                        )
                        result.line_findings.setdefault(line_id, []).append(LineFinding.DUPLICATE_REMITTANCE_LINE)
                else:
                    # Conflicting duplicates: quarantine ALL instances in batch
                    for conflicting_rec in records:
                        result.quarantined_records.append(
                            QuarantinedRemittanceRow(
                                raw_row=conflicting_rec.raw_row,
                                error_code=LineFinding.CONFLICTING_DUPLICATE_ROW.value,
                                reason=f"Conflicting duplicate line {line_id} with varying payloads in same batch",
                                line_id=line_id,
                                normalized_key=conflicting_rec.normalized_key,
                                parsed_record=conflicting_rec,
                            )
                        )
                        result.line_findings.setdefault(line_id, []).append(LineFinding.CONFLICTING_DUPLICATE_ROW)

    return result
