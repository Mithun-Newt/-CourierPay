from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict


class ReconciliationRunRequest(BaseModel):
    as_of_date: date | None = None


class ReconciliationRunResponse(BaseModel):
    run_id: str
    executed_at: datetime
    as_of_date: date
    status: str
    total_orders_evaluated: int
    settled_orders_count: int
    discrepant_orders_count: int
    total_expected_cod: Decimal
    total_collected_cod: Decimal
    total_absolute_cod_variance: Decimal
    net_cod_gap: Decimal
    summary: dict | None = None

    model_config = ConfigDict(from_attributes=True)


class ReconciliationRunDetailResponse(ReconciliationRunResponse):
    order_status_counts: dict[str, int] = {}
    sla_status_counts: dict[str, int] = {}
    line_finding_counts: dict[str, int] = {}
