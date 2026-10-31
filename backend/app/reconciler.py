"""Core deterministic reconciliation engine for CourierPay."""

from datetime import date, timedelta
from decimal import Decimal

from app.models import (
    LineFinding,
    OrderRecord,
    OrderStatus,
    QuarantinedRemittanceRow,
    ReconciliationResult,
    ReconciliationRunSummary,
    RemittanceRecord,
    ShipmentStatus,
)


def reconcile(
    orders: list[OrderRecord],
    remittances: list[RemittanceRecord],
    quarantined_remittances: list[QuarantinedRemittanceRow] | None = None,
    as_of_date: date | None = None,
    tolerance: Decimal = Decimal("0.01"),
    sla_days: int = 7,
    existing_line_findings: dict[str, list[LineFinding]] | None = None,
) -> ReconciliationRunSummary:
    """Execute deterministic reconciliation according to docs/data-contract.md rules.

    Args:
        orders: List of validated OrderRecords.
        remittances: List of accepted RemittanceRecords (post-deduplication).
        quarantined_remittances: Quarantined or rejected remittance rows.
        as_of_date: Execution evaluation date (mandatory for reproducibility).
        tolerance: Net payment arithmetic tolerance in INR (default ₹0.01).
        sla_days: Settlement SLA window in calendar days (default 7 days).
        existing_line_findings: Pre-existing findings from deduplication.

    Returns:
        ReconciliationRunSummary with individual order outcomes and aggregate counts.
    """
    if as_of_date is None:
        raise ValueError("as_of_date is mandatory for deterministic reconciliation")

    quarantined = quarantined_remittances or []
    line_findings: dict[str, list[LineFinding]] = {}
    if existing_line_findings:
        for k, v in existing_line_findings.items():
            line_findings[k] = list(v)

    # 1. Index orders by normalized key (courier_code, awb)
    orders_by_key: dict[tuple[str, str], OrderRecord] = {o.normalized_key: o for o in orders}

    # 2. Index accepted remittances by normalized key
    accepted_by_key: dict[tuple[str, str], list[RemittanceRecord]] = {}
    for rem in remittances:
        accepted_by_key.setdefault(rem.normalized_key, []).append(rem)

    # 3. Index quarantined remittances by normalized key
    quarantined_by_key: dict[tuple[str, str], list[QuarantinedRemittanceRow]] = {}
    for q in quarantined:
        if q.normalized_key:
            quarantined_by_key.setdefault(q.normalized_key, []).append(q)

    # 4. Assess line-level findings on all accepted remittances
    unmatched_remittances: list[RemittanceRecord] = []
    for rem in remittances:
        # Match verification
        if rem.normalized_key not in orders_by_key:
            line_findings.setdefault(rem.remittance_line_id, []).append(LineFinding.UNMATCHED_REMITTANCE)
            unmatched_remittances.append(rem)

        # Line arithmetic check
        if rem.net_difference > tolerance:
            line_findings.setdefault(rem.remittance_line_id, []).append(LineFinding.SETTLEMENT_ARITHMETIC_MISMATCH)

    # 5. Evaluate each order following Section 6.1 strict precedence hierarchy
    order_results: list[ReconciliationResult] = []

    for order in orders:
        key = order.normalized_key
        matched_accepted = accepted_by_key.get(key, [])
        matched_quarantined = quarantined_by_key.get(key, [])
        blocking_reasons: list[str] = []

        # Check for date logic sequences (remittance_date < order_date)
        for rem in matched_accepted:
            if rem.remittance_date < order.order_date:
                blocking_reasons.append(
                    f"Remittance date {rem.remittance_date} precedes order date {order.order_date}"
                )

        status: OrderStatus

        # Precedence Tier 1: EXCLUDED_NON_DELIVERED
        if order.shipment_status != ShipmentStatus.DELIVERED:
            status = OrderStatus.EXCLUDED_NON_DELIVERED
            for rem in matched_accepted:
                if rem.cod_collected > Decimal("0.00"):
                    line_findings.setdefault(rem.remittance_line_id, []).append(
                        LineFinding.UNEXPECTED_REMITTANCE_NON_DELIVERED
                    )

        # Precedence Tier 2: EXCLUDED_NON_COD
        elif order.cod_amount == Decimal("0.00"):
            status = OrderStatus.EXCLUDED_NON_COD
            for rem in matched_accepted:
                if rem.cod_collected > Decimal("0.00"):
                    line_findings.setdefault(rem.remittance_line_id, []).append(
                        LineFinding.UNEXPECTED_COD_ON_NON_COD_ORDER
                    )

        # Precedence Tier 3: BLOCKED_BY_INPUT_ISSUE
        # Check if any associated remittance row was rejected or conflicting
        else:
            has_input_issue = False
            for q in matched_quarantined:
                # An identical duplicate does not block the order if one copy was accepted
                if q.error_code != LineFinding.DUPLICATE_REMITTANCE_LINE.value:
                    has_input_issue = True
                    blocking_reasons.append(f"Rejected or conflicting remittance row: {q.error_code} ({q.reason})")

            if blocking_reasons:
                has_input_issue = True

            if has_input_issue:
                status = OrderStatus.BLOCKED_BY_INPUT_ISSUE

            # Precedence Tier 4: BLOCKED_BY_LINE_DISCREPANCY
            # Check if any accepted line has a settlement arithmetic mismatch
            else:
                has_arithmetic_mismatch = False
                for rem in matched_accepted:
                    if LineFinding.SETTLEMENT_ARITHMETIC_MISMATCH in line_findings.get(rem.remittance_line_id, []):
                        has_arithmetic_mismatch = True
                        blocking_reasons.append(
                            f"Line {rem.remittance_line_id} arithmetic mismatch: calculated net "
                            f"{rem.calculated_net} vs reported net {rem.net_paid}"
                        )
                if has_arithmetic_mismatch:
                    status = OrderStatus.BLOCKED_BY_LINE_DISCREPANCY

                # Precedence Tiers 5 & 6: Zero accepted lines
                elif len(matched_accepted) == 0:
                    assert order.delivery_date is not None
                    settlement_deadline = order.delivery_date + timedelta(days=sla_days)
                    if as_of_date <= settlement_deadline:
                        status = OrderStatus.AWAITING_REMITTANCE
                    else:
                        status = OrderStatus.MISSING_REMITTANCE

                # Precedence Tiers 7, 8, 9, 10: >= 1 accepted lines with valid arithmetic
                else:
                    total_collected = sum(r.cod_collected for r in matched_accepted)
                    delta = total_collected - order.cod_amount
                    assert order.delivery_date is not None
                    settlement_deadline = order.delivery_date + timedelta(days=sla_days)

                    if delta > tolerance:
                        status = OrderStatus.OVERCOLLECTED_COD
                    elif abs(delta) <= tolerance:
                        status = OrderStatus.SETTLED
                    else:
                        # Undercollection
                        if as_of_date <= settlement_deadline:
                            status = OrderStatus.PARTIALLY_SETTLED_WITHIN_SLA
                        else:
                            status = OrderStatus.UNDERCOLLECTED_COD

        # Calculate observed totals
        total_cod = sum(r.cod_collected for r in matched_accepted)
        cod_diff = total_cod - order.cod_amount

        # Collect line findings for matched lines
        matched_findings: dict[str, list[LineFinding]] = {}
        for rem in matched_accepted:
            matched_findings[rem.remittance_line_id] = line_findings.get(rem.remittance_line_id, [])

        order_results.append(
            ReconciliationResult(
                order_id=order.order_id,
                awb=order.awb,
                courier_code=order.courier_code,
                order_status=status,
                expected_cod=order.cod_amount,
                total_cod_collected=total_cod,
                cod_difference=cod_diff,
                accepted_lines=matched_accepted,
                line_findings=matched_findings,
                blocking_reasons=blocking_reasons,
                associated_quarantined_rows=matched_quarantined,
            )
        )

    # 6. Aggregate findings for unmatched remittances
    unmatched_findings: dict[str, list[LineFinding]] = {}
    for rem in unmatched_remittances:
        if rem.remittance_line_id in line_findings:
            unmatched_findings[rem.remittance_line_id] = line_findings[rem.remittance_line_id]

    # 7. Summary metrics
    status_counts: dict[OrderStatus, int] = {}
    for r in order_results:
        status_counts[r.order_status] = status_counts.get(r.order_status, 0) + 1

    finding_counts: dict[LineFinding, int] = {}
    for findings in line_findings.values():
        for f in findings:
            finding_counts[f] = finding_counts.get(f, 0) + 1

    return ReconciliationRunSummary(
        as_of_date=as_of_date,
        tolerance=tolerance,
        sla_days=sla_days,
        orders_count=len(orders),
        remittances_count=len(remittances),
        order_results=order_results,
        unmatched_remittances=unmatched_remittances,
        unmatched_findings=unmatched_findings,
        quarantined_remittances=quarantined,
        status_counts=status_counts,
        finding_counts=finding_counts,
    )
