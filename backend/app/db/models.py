import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    String,
    Integer,
    Numeric,
    Date,
    DateTime,
    Text,
    JSON,
    ForeignKey,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    import_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # ORDERS or REMITTANCES
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)  # SUCCESS, PARTIAL_SUCCESS, FAILED
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quarantined_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    orders: Mapped[list["Order"]] = relationship("Order", back_populates="import_batch", cascade="all, delete-orphan")
    remittances: Mapped[list["Remittance"]] = relationship("Remittance", back_populates="import_batch", cascade="all, delete-orphan")
    quarantined: Mapped[list["QuarantinedRow"]] = relationship("QuarantinedRow", back_populates="import_batch", cascade="all, delete-orphan")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    import_batch_id: Mapped[str] = mapped_column(String(36), ForeignKey("import_batches.id"), nullable=False, index=True)
    order_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    awb: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    courier_code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    shipment_status: Mapped[str] = mapped_column(String(50), nullable=False)
    delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    cod_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    matching_key: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    import_batch: Mapped["ImportBatch"] = relationship("ImportBatch", back_populates="orders")


class Remittance(Base):
    __tablename__ = "remittances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    import_batch_id: Mapped[str] = mapped_column(String(36), ForeignKey("import_batches.id"), nullable=False, index=True)
    remittance_line_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    remittance_reference: Mapped[str] = mapped_column(String(100), nullable=False)
    awb: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    courier_code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    remittance_date: Mapped[date] = mapped_column(Date, nullable=False)
    cod_collected: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    freight_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cod_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    other_deductions: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    net_paid: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    matching_key: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    import_batch: Mapped["ImportBatch"] = relationship("ImportBatch", back_populates="remittances")


class QuarantinedRow(Base):
    __tablename__ = "quarantined_rows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    import_batch_id: Mapped[str] = mapped_column(String(36), ForeignKey("import_batches.id"), nullable=False, index=True)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    remittance_line_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    matching_key: Mapped[str | None] = mapped_column(String(150), nullable=True, index=True)
    raw_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    error_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    failure_reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    import_batch: Mapped["ImportBatch"] = relationship("ImportBatch", back_populates="quarantined")


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    parameters: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="COMPLETED")
    total_orders_evaluated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    settled_orders_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discrepant_orders_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_expected_cod: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_collected_cod: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_absolute_cod_variance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    net_cod_gap: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    order_results: Mapped[list["OrderResult"]] = relationship(
        "OrderResult", back_populates="reconciliation_run", cascade="all, delete-orphan"
    )
    line_findings: Mapped[list["LineFinding"]] = relationship(
        "LineFinding", back_populates="reconciliation_run", cascade="all, delete-orphan"
    )


class OrderResult(Base):
    __tablename__ = "order_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    reconciliation_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reconciliation_runs.id"), nullable=False, index=True
    )
    order_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    matching_key: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    order_status: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    expected_cod: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    observed_cod: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discrepancy_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    settlement_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    sla_status: Mapped[str] = mapped_column(String(50), nullable=False)
    audit_flags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    reconciliation_run: Mapped["ReconciliationRun"] = relationship(
        "ReconciliationRun", back_populates="order_results"
    )


class LineFinding(Base):
    __tablename__ = "line_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    reconciliation_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reconciliation_runs.id"), nullable=False, index=True
    )
    matching_key: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    remittance_line_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    finding_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    expected_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    observed_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    reconciliation_run: Mapped["ReconciliationRun"] = relationship(
        "ReconciliationRun", back_populates="line_findings"
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False, default="system")
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
