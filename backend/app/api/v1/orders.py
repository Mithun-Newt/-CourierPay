from datetime import date
from math import ceil
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import Order, OrderResult, ReconciliationRun
from app.schemas.common import PaginationMeta
from app.schemas.orders import OrderListItem, OrderResultSummary, PaginatedOrdersResponse

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.get(
    "",
    response_model=PaginatedOrdersResponse,
    summary="List and filter ingested orders with latest reconciliation status",
)
def list_orders(
    order_id: str | None = None,
    awb: str | None = None,
    courier_code: str | None = None,
    shipment_status: str | None = None,
    reconciliation_status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedOrdersResponse:
    query = db.query(Order)

    if order_id:
        query = query.filter(Order.order_id == order_id)
    if awb:
        query = query.filter(Order.awb == awb)
    if courier_code:
        query = query.filter(Order.courier_code == courier_code.upper())
    if shipment_status:
        query = query.filter(Order.shipment_status == shipment_status.upper())
    if date_from:
        query = query.filter(Order.order_date >= date_from)
    if date_to:
        query = query.filter(Order.order_date <= date_to)

    total_items = query.count()
    offset = (page - 1) * page_size
    orders = query.order_by(desc(Order.order_date), Order.order_id.asc()).offset(offset).limit(page_size).all()

    # Pre-fetch latest order results for retrieved orders
    order_ids = [o.order_id for o in orders]
    latest_results_map: dict[str, OrderResultSummary] = {}

    if order_ids:
        # Fetch the most recent reconciliation run ID
        latest_run = db.query(ReconciliationRun).order_by(desc(ReconciliationRun.executed_at)).first()
        if latest_run:
            results = (
                db.query(OrderResult)
                .filter(
                    OrderResult.reconciliation_run_id == latest_run.id,
                    OrderResult.order_id.in_(order_ids),
                )
                .all()
            )
            for res in results:
                latest_results_map[res.order_id] = OrderResultSummary(
                    order_status=res.order_status,
                    expected_cod=res.expected_cod,
                    observed_cod=res.observed_cod,
                    discrepancy_amount=res.discrepancy_amount,
                    settlement_deadline=res.settlement_deadline,
                    sla_status=res.sla_status,
                    audit_flags=res.audit_flags,
                )

    items = [
        OrderListItem(
            order_id=o.order_id,
            awb=o.awb,
            courier_code=o.courier_code,
            order_date=o.order_date,
            shipment_status=o.shipment_status,
            delivery_date=o.delivery_date,
            cod_amount=o.cod_amount,
            currency=o.currency,
            matching_key=o.matching_key,
            latest_result=latest_results_map.get(o.order_id),
        )
        for o in orders
    ]

    # Filter by reconciliation status if requested
    if reconciliation_status:
        items = [i for i in items if i.latest_result and i.latest_result.order_status == reconciliation_status]

    total_pages = ceil(total_items / page_size) if total_items > 0 else 0

    return PaginatedOrdersResponse(
        items=items,
        pagination=PaginationMeta(
            page=page,
            page_size=page_size,
            total_items=total_items,
            total_pages=total_pages,
        ),
    )
