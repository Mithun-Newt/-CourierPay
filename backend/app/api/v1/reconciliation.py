from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import LineFinding, OrderResult, ReconciliationRun
from app.schemas.reconciliation import (
    ReconciliationRunDetailResponse,
    ReconciliationRunRequest,
    ReconciliationRunResponse,
)
from app.services.reconciliation_service import run_reconciliation

router = APIRouter(prefix="/reconciliation-runs", tags=["Reconciliation"])


@router.post(
    "",
    response_model=ReconciliationRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Trigger a deterministic reconciliation run",
)
def create_reconciliation_run(
    payload: ReconciliationRunRequest | None = None,
    db: Session = Depends(get_db),
) -> ReconciliationRunResponse:
    as_of_date = payload.as_of_date if payload else None
    run = run_reconciliation(db=db, as_of_date=as_of_date)

    return ReconciliationRunResponse(
        run_id=run.id,
        executed_at=run.executed_at,
        as_of_date=run.as_of_date,
        status=run.status,
        total_orders_evaluated=run.total_orders_evaluated,
        settled_orders_count=run.settled_orders_count,
        discrepant_orders_count=run.discrepant_orders_count,
        total_expected_cod=run.total_expected_cod,
        total_collected_cod=run.total_collected_cod,
        total_absolute_cod_variance=run.total_absolute_cod_variance,
        net_cod_gap=run.net_cod_gap,
        summary=run.summary,
    )


@router.get(
    "/{run_id}",
    response_model=ReconciliationRunDetailResponse,
    summary="Get reconciliation run details and metric breakdown",
)
def get_reconciliation_run(
    run_id: str,
    db: Session = Depends(get_db),
) -> ReconciliationRunDetailResponse:
    run = db.query(ReconciliationRun).filter(ReconciliationRun.id == run_id).first()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reconciliation run {run_id} not found",
        )

    # Calculate status counts from order_results
    order_results = db.query(OrderResult).filter(OrderResult.reconciliation_run_id == run_id).all()
    order_status_counts: dict[str, int] = {}
    sla_status_counts: dict[str, int] = {}

    for ores in order_results:
        order_status_counts[ores.order_status] = order_status_counts.get(ores.order_status, 0) + 1
        sla_status_counts[ores.sla_status] = sla_status_counts.get(ores.sla_status, 0) + 1

    # Calculate finding counts from line_findings
    findings = db.query(LineFinding).filter(LineFinding.reconciliation_run_id == run_id).all()
    finding_counts: dict[str, int] = {}
    for f in findings:
        finding_counts[f.finding_code] = finding_counts.get(f.finding_code, 0) + 1

    return ReconciliationRunDetailResponse(
        run_id=run.id,
        executed_at=run.executed_at,
        as_of_date=run.as_of_date,
        status=run.status,
        total_orders_evaluated=run.total_orders_evaluated,
        settled_orders_count=run.settled_orders_count,
        discrepant_orders_count=run.discrepant_orders_count,
        total_expected_cod=run.total_expected_cod,
        total_collected_cod=run.total_collected_cod,
        total_absolute_cod_variance=run.total_absolute_cod_variance,
        net_cod_gap=run.net_cod_gap,
        summary=run.summary,
        order_status_counts=order_status_counts,
        sla_status_counts=sla_status_counts,
        line_finding_counts=finding_counts,
    )
