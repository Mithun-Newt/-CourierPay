from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    LineFinding as LineFindingEntity,
    Order,
    OrderResult as OrderResultEntity,
    QuarantinedRow,
    ReconciliationRun,
    Remittance,
)
from app.models import (
    LineFinding,
    OrderRecord,
    OrderStatus,
    QuarantinedRemittanceRow,
    RemittanceRecord,
    ShipmentStatus,
)
from app.reconciler import reconcile


def run_reconciliation(db: Session, as_of_date: date | None = None) -> ReconciliationRun:
    """Executes deterministic reconciliation over current database state and persists outcomes."""
    if as_of_date is None:
        as_of_date = datetime.now(timezone.utc).date()

    # 1. Fetch active orders from DB
    db_orders = db.query(Order).all()
    order_records = [
        OrderRecord(
            order_id=o.order_id,
            awb=o.awb,
            courier_code=o.courier_code,
            order_date=o.order_date,
            shipment_status=ShipmentStatus(o.shipment_status),
            delivery_date=o.delivery_date,
            cod_amount=o.cod_amount,
            currency=o.currency,
        )
        for o in db_orders
    ]

    # Map order_id to delivery_date for SLA calculations
    delivery_date_by_order: dict[str, date | None] = {o.order_id: o.delivery_date for o in db_orders}

    # 2. Fetch active remittances from DB
    db_remittances = db.query(Remittance).all()
    remittance_records = [
        RemittanceRecord(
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
        for r in db_remittances
    ]

    # 3. Fetch quarantined rows from DB
    db_quarantined = db.query(QuarantinedRow).all()
    quarantined_records = []
    for q in db_quarantined:
        norm_key = None
        if q.matching_key and ":" in q.matching_key:
            parts = q.matching_key.split(":", 1)
            norm_key = (parts[0], parts[1])
        quarantined_records.append(
            QuarantinedRemittanceRow(
                raw_row=q.raw_payload or {},
                error_code=q.error_code,
                reason=q.failure_reason,
                line_id=q.remittance_line_id,
                normalized_key=norm_key,
            )
        )

    # 4. Execute deterministic pure-domain reconciliation engine
    summary = reconcile(
        orders=order_records,
        remittances=remittance_records,
        quarantined_remittances=quarantined_records,
        as_of_date=as_of_date,
    )

    # 5. Compute summary metrics
    total_orders = len(summary.order_results)
    settled_orders = summary.status_counts.get(OrderStatus.SETTLED, 0)

    # Non-settled and non-excluded orders are treated as exceptions / discrepant
    excluded_count = (
        summary.status_counts.get(OrderStatus.EXCLUDED_NON_DELIVERED, 0)
        + summary.status_counts.get(OrderStatus.EXCLUDED_NON_COD, 0)
    )
    discrepant_orders = total_orders - settled_orders - excluded_count

    total_expected_cod = sum((r.expected_cod for r in summary.order_results), Decimal("0.00"))
    total_collected_cod = sum((r.total_cod_collected for r in summary.order_results), Decimal("0.00"))
    total_absolute_cod_variance = sum((abs(r.cod_difference) for r in summary.order_results), Decimal("0.00"))
    net_cod_gap = total_expected_cod - total_collected_cod

    # Convert enum counts to string keys for JSON serialization
    serialized_status_counts = {k.value: v for k, v in summary.status_counts.items()}
    serialized_finding_counts = {k.value: v for k, v in summary.finding_counts.items()}

    run = ReconciliationRun(
        as_of_date=as_of_date,
        parameters={"tolerance": "0.01", "sla_days": 7},
        status="COMPLETED",
        total_orders_evaluated=total_orders,
        settled_orders_count=settled_orders,
        discrepant_orders_count=discrepant_orders,
        total_expected_cod=total_expected_cod,
        total_collected_cod=total_collected_cod,
        total_absolute_cod_variance=total_absolute_cod_variance,
        net_cod_gap=net_cod_gap,
        summary={
            "status_counts": serialized_status_counts,
            "finding_counts": serialized_finding_counts,
            "unmatched_remittances_count": len(summary.unmatched_remittances),
        },
    )
    db.add(run)
    db.flush()

    # 6. Persist order results
    for res in summary.order_results:
        del_date = delivery_date_by_order.get(res.order_id)
        deadline = (del_date + timedelta(days=7)) if del_date else None

        if res.order_status == OrderStatus.SETTLED:
            sla_status = "SETTLED"
        elif del_date:
            sla_status = "WITHIN_SLA" if as_of_date <= deadline else "BREACHED_SLA"
        else:
            sla_status = "NOT_APPLICABLE"

        # Collect finding names for audit flags
        audit_flags: list[str] = list(res.blocking_reasons)
        for line_findings in res.line_findings.values():
            for f in line_findings:
                audit_flags.append(f.value)

        order_res_entity = OrderResultEntity(
            reconciliation_run_id=run.id,
            order_id=res.order_id,
            matching_key=f"{res.courier_code}:{res.awb}",
            order_status=res.order_status.value,
            expected_cod=res.expected_cod,
            observed_cod=res.total_cod_collected,
            discrepancy_amount=res.cod_difference,
            settlement_deadline=deadline,
            sla_status=sla_status,
            audit_flags=audit_flags,
        )
        db.add(order_res_entity)

        # 7. Persist line findings attached to this order's lines
        for line_id, findings in res.line_findings.items():
            for finding in findings:
                lf_entity = LineFindingEntity(
                    reconciliation_run_id=run.id,
                    matching_key=f"{res.courier_code}:{res.awb}",
                    remittance_line_id=line_id,
                    finding_code=finding.value,
                    expected_amount=None,
                    observed_amount=None,
                    details=f"Finding on line {line_id} for order {res.order_id}",
                )
                db.add(lf_entity)

    # 8. Persist findings for unmatched remittances
    for rem in summary.unmatched_remittances:
        findings = summary.unmatched_findings.get(rem.remittance_line_id, [LineFinding.UNMATCHED_REMITTANCE])
        for finding in findings:
            lf_entity = LineFindingEntity(
                reconciliation_run_id=run.id,
                matching_key=f"{rem.courier_code}:{rem.awb}",
                remittance_line_id=rem.remittance_line_id,
                finding_code=finding.value,
                expected_amount=Decimal("0.00"),
                observed_amount=rem.cod_collected,
                details=f"Remittance line {rem.remittance_line_id} matched no known order",
            )
            db.add(lf_entity)

    # 9. Audit log entry
    audit_log = AuditLog(
        entity_type="RECONCILIATION_RUN",
        entity_id=run.id,
        action="RUN_COMPLETED",
        details={
            "as_of_date": as_of_date.isoformat(),
            "total_orders_evaluated": total_orders,
            "settled_orders_count": settled_orders,
            "discrepant_orders_count": discrepant_orders,
        },
    )
    db.add(audit_log)

    db.commit()
    db.refresh(run)
    return run
