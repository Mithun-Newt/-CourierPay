from datetime import date
from decimal import Decimal
from pydantic import BaseModel, ConfigDict
from app.schemas.common import PaginationMeta


class LineFindingSummary(BaseModel):
    finding_code: str
    remittance_line_id: str | None = None
    expected_amount: Decimal | None = None
    observed_amount: Decimal | None = None
    details: str | None = None

    model_config = ConfigDict(from_attributes=True)


class OrderResultSummary(BaseModel):
    order_status: str
    expected_cod: Decimal
    observed_cod: Decimal
    discrepancy_amount: Decimal
    settlement_deadline: date | None = None
    sla_status: str
    audit_flags: list[str] | None = None

    model_config = ConfigDict(from_attributes=True)


class OrderListItem(BaseModel):
    order_id: str
    awb: str
    courier_code: str
    order_date: date
    shipment_status: str
    delivery_date: date | None = None
    cod_amount: Decimal
    currency: str
    matching_key: str
    latest_result: OrderResultSummary | None = None

    model_config = ConfigDict(from_attributes=True)


class PaginatedOrdersResponse(BaseModel):
    items: list[OrderListItem]
    pagination: PaginationMeta


class ExceptionItem(BaseModel):
    order_id: str
    awb: str
    courier_code: str
    matching_key: str
    order_status: str
    expected_cod: Decimal
    observed_cod: Decimal
    discrepancy_amount: Decimal
    settlement_deadline: date | None = None
    sla_status: str
    audit_flags: list[str] | None = None
    line_findings: list[LineFindingSummary] = []

    model_config = ConfigDict(from_attributes=True)


class PaginatedExceptionsResponse(BaseModel):
    items: list[ExceptionItem]
    pagination: PaginationMeta
