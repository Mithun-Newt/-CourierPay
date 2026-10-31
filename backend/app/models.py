"""Domain models, enums, and data classes for CourierPay reconciliation."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any


class ShipmentStatus(str, Enum):
    """Lifecycle status of a shipment in the merchant OMS."""
    DELIVERED = "DELIVERED"
    IN_TRANSIT = "IN_TRANSIT"
    RTO = "RTO"
    CANCELLED = "CANCELLED"


class OrderStatus(str, Enum):
    """Primary reconciliation status for an e-commerce order."""
    EXCLUDED_NON_DELIVERED = "EXCLUDED_NON_DELIVERED"
    EXCLUDED_NON_COD = "EXCLUDED_NON_COD"
    BLOCKED_BY_INPUT_ISSUE = "BLOCKED_BY_INPUT_ISSUE"
    BLOCKED_BY_LINE_DISCREPANCY = "BLOCKED_BY_LINE_DISCREPANCY"
    AWAITING_REMITTANCE = "AWAITING_REMITTANCE"
    MISSING_REMITTANCE = "MISSING_REMITTANCE"
    OVERCOLLECTED_COD = "OVERCOLLECTED_COD"
    SETTLED = "SETTLED"
    PARTIALLY_SETTLED_WITHIN_SLA = "PARTIALLY_SETTLED_WITHIN_SLA"
    UNDERCOLLECTED_COD = "UNDERCOLLECTED_COD"


class LineFinding(str, Enum):
    """Discrete finding code attached to an individual remittance line."""
    UNMATCHED_REMITTANCE = "UNMATCHED_REMITTANCE"
    DUPLICATE_REMITTANCE_LINE = "DUPLICATE_REMITTANCE_LINE"
    CONFLICTING_DUPLICATE_ROW = "CONFLICTING_DUPLICATE_ROW"
    SETTLEMENT_ARITHMETIC_MISMATCH = "SETTLEMENT_ARITHMETIC_MISMATCH"
    UNEXPECTED_REMITTANCE_NON_DELIVERED = "UNEXPECTED_REMITTANCE_NON_DELIVERED"
    UNEXPECTED_COD_ON_NON_COD_ORDER = "UNEXPECTED_COD_ON_NON_COD_ORDER"


class IngestionErrorCode(str, Enum):
    """Error code identifying an input validation or structural failure."""
    MALFORMED_CSV_STRUCTURE = "MALFORMED_CSV_STRUCTURE"
    REPEATED_FILE_UPLOAD = "REPEATED_FILE_UPLOAD"
    DUPLICATE_ORDER_IDENTITY = "DUPLICATE_ORDER_IDENTITY"
    INVALID_IDENTIFIER_FORMAT = "INVALID_IDENTIFIER_FORMAT"
    INVALID_RECORD_FORMAT = "INVALID_RECORD_FORMAT"
    NEGATIVE_AMOUNT_ERROR = "NEGATIVE_AMOUNT_ERROR"
    CURRENCY_MISMATCH_ERROR = "CURRENCY_MISMATCH_ERROR"
    INVALID_DATE_SEQUENCE_ERROR = "INVALID_DATE_SEQUENCE_ERROR"


@dataclass(frozen=True)
class OrderRecord:
    """An e-commerce order record from orders.csv."""
    order_id: str
    awb: str
    courier_code: str
    order_date: date
    shipment_status: ShipmentStatus
    delivery_date: date | None
    cod_amount: Decimal
    currency: str = "INR"
    raw_row: dict[str, str] = field(default_factory=dict, hash=False, compare=False)

    @property
    def normalized_key(self) -> tuple[str, str]:
        """Canonical matching key: (courier_code, awb)."""
        return (self.courier_code, self.awb)


@dataclass(frozen=True)
class RemittanceRecord:
    """A single courier remittance line item from remittances.csv."""
    remittance_line_id: str
    remittance_reference: str
    awb: str
    courier_code: str
    remittance_date: date
    cod_collected: Decimal
    freight_fee: Decimal
    cod_fee: Decimal
    other_deductions: Decimal
    net_paid: Decimal
    currency: str = "INR"
    raw_row: dict[str, str] = field(default_factory=dict, hash=False, compare=False)

    @property
    def normalized_key(self) -> tuple[str, str]:
        """Canonical matching key: (courier_code, awb)."""
        return (self.courier_code, self.awb)

    @property
    def calculated_net(self) -> Decimal:
        """Calculated net payment = cod_collected - freight_fee - cod_fee - other_deductions."""
        return self.cod_collected - self.freight_fee - self.cod_fee - self.other_deductions

    @property
    def net_difference(self) -> Decimal:
        """Absolute difference between calculated net and reported net_paid."""
        return abs(self.calculated_net - self.net_paid)

    @property
    def normalized_payload(self) -> tuple[str, str, str, str, str, Decimal, Decimal, Decimal, Decimal, Decimal, str]:
        """Normalized 11-tuple representing complete field payload."""
        return (
            self.remittance_line_id,
            self.remittance_reference,
            self.awb,
            self.courier_code,
            self.remittance_date.isoformat(),
            self.cod_collected,
            self.freight_fee,
            self.cod_fee,
            self.other_deductions,
            self.net_paid,
            self.currency,
        )


@dataclass
class QuarantinedRemittanceRow:
    """A remittance row that failed validation or was quarantined as a duplicate/conflict."""
    raw_row: dict[str, str]
    error_code: str
    reason: str
    line_id: str | None = None
    normalized_key: tuple[str, str] | None = None
    parsed_record: RemittanceRecord | None = None


@dataclass
class ReconciliationResult:
    """Reconciliation outcome for an individual order."""
    order_id: str
    awb: str
    courier_code: str
    order_status: OrderStatus
    expected_cod: Decimal
    total_cod_collected: Decimal
    cod_difference: Decimal
    accepted_lines: list[RemittanceRecord] = field(default_factory=list)
    line_findings: dict[str, list[LineFinding]] = field(default_factory=dict)
    blocking_reasons: list[str] = field(default_factory=list)
    associated_quarantined_rows: list[QuarantinedRemittanceRow] = field(default_factory=list)


@dataclass
class ReconciliationRunSummary:
    """Aggregate report of a reconciliation execution run."""
    as_of_date: date
    tolerance: Decimal
    sla_days: int
    orders_count: int
    remittances_count: int
    order_results: list[ReconciliationResult] = field(default_factory=list)
    unmatched_remittances: list[RemittanceRecord] = field(default_factory=list)
    unmatched_findings: dict[str, list[LineFinding]] = field(default_factory=dict)
    quarantined_remittances: list[QuarantinedRemittanceRow] = field(default_factory=list)
    status_counts: dict[OrderStatus, int] = field(default_factory=dict)
    finding_counts: dict[LineFinding, int] = field(default_factory=dict)
