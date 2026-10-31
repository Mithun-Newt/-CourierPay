from math import ceil
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import LineFinding, OrderResult, ReconciliationRun
from app.models import OrderStatus
from app.schemas.common import PaginationMeta
from app.schemas.orders import ExceptionItem, LineFindingSummary, PaginatedExceptionsResponse

router = APIRouter(prefix="/exceptions", tags=["Exceptions"])

DEFAULT_EXCEPTION_STATUSES = [
    OrderStatus.OVERCOLLECTED_COD.value,
    OrderStatus.UNDERCOLLECTED_COD.value,
    OrderStatus.BLOCKED_BY_INPUT_ISSUE.value,
    OrderStatus.BLOCKED_BY_LINE_DISCREPANCY.value,
    OrderStatus.MISSING_REMITTANCE.value,
    OrderStatus.AWAITING_REMITTANCE.value,
    OrderStatus.PARTIALLY_SETTLED_WITHIN_SLA.value,
]


@router.get(
    "",
    response_model=PaginatedExceptionsResponse,
    summary="List reconciliation discrepancy exceptions requiring review",
)
def list_exceptions(
    order_status: str | None = None,
    courier_code: str | None = None,
    sla_status: str | None = None,
    run_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedExceptionsResponse:
    # If run_id not provided, resolve the latest reconciliation run
    target_run_id = run_id
    if not target_run_id:
        latest_run = db.query(ReconciliationRun).order_by(desc(ReconciliationRun.executed_at)).first()
        if not latest_run:
            return PaginatedExceptionsResponse(
                items=[],
                pagination=PaginationMeta(page=page, page_size=page_size, total_items=0, total_pages=0),
            )
        target_run_id = latest_run.id

    query = db.query(OrderResult).filter(OrderResult.reconciliation_run_id == target_run_id)

    if order_status:
        query = query.filter(OrderResult.order_status == order_status.upper())
    else:
        query = query.filter(OrderResult.order_status.in_(DEFAULT_EXCEPTION_STATUSES))

    if sla_status:
        query = query.filter(OrderResult.sla_status == sla_status.upper())

    if courier_code:
        prefix = f"{courier_code.upper()}:"
        query = query.filter(OrderResult.matching_key.like(f"{prefix}%"))

    total_items = query.count()
    offset = (page - 1) * page_size
    results = query.order_by(OrderResult.order_id.asc()).offset(offset).limit(page_size).all()

    # Pre-fetch line findings for these matching keys in this run
    matching_keys = [r.matching_key for r in results]
    findings_map: dict[str, list[LineFindingSummary]] = {}

    if matching_keys:
        findings = (
            db.query(LineFinding)
            .filter(
                LineFinding.reconciliation_run_id == target_run_id,
                LineFinding.matching_key.in_(matching_keys),
            )
            .all()
        )
        for f in findings:
            findings_map.setdefault(f.matching_key, []).append(
                LineFindingSummary(
                    finding_code=f.finding_code,
                    remittance_line_id=f.remittance_line_id,
                    expected_amount=f.expected_amount,
                    observed_amount=f.observed_amount,
                    details=f.details,
                )
            )

    items = []
    for r in results:
        parts = r.matching_key.split(":", 1)
        c_code = parts[0] if len(parts) > 1 else ""
        awb_code = parts[1] if len(parts) > 1 else ""

        items.append(
            ExceptionItem(
                order_id=r.order_id,
                awb=awb_code,
                courier_code=c_code,
                matching_key=r.matching_key,
                order_status=r.order_status,
                expected_cod=r.expected_cod,
                observed_cod=r.observed_cod,
                discrepancy_amount=r.discrepancy_amount,
                settlement_deadline=r.settlement_deadline,
                sla_status=r.sla_status,
                audit_flags=r.audit_flags or [],
                line_findings=findings_map.get(r.matching_key, []),
            )
        )

    total_pages = ceil(total_items / page_size) if total_items > 0 else 0

    return PaginatedExceptionsResponse(
        items=items,
        pagination=PaginationMeta(
            page=page,
            page_size=page_size,
            total_items=total_items,
            total_pages=total_pages,
        ),
    )
