from decimal import Decimal
import io
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.db.base import Base
from app.db import models  # noqa: F401
from app.main import app

# In-memory SQLite engine for fast, isolated test execution
TEST_DATABASE_URL = "sqlite:///:memory:"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="function")
def db_session():
    """Provides a clean, isolated database session for each test function."""
    Base.metadata.create_all(bind=test_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(scope="function")
def client(db_session):
    """Provides a FastAPI test client with the database session overridden."""
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def sample_orders_csv():
    return (
        "order_id,awb,courier_code,order_date,shipment_status,delivery_date,cod_amount,currency\n"
        "ORD-101,AWB-101,BLUEDART,2026-10-01,DELIVERED,2026-10-03,1500.00,INR\n"
        "ORD-102,AWB-102,DELHIVERY,2026-10-02,DELIVERED,2026-10-04,850.50,INR\n"
        "ORD-103,AWB-103,EKART,2026-10-02,IN_TRANSIT,,1200.00,INR\n"
    ).encode("utf-8")


@pytest.fixture
def sample_remittances_csv():
    return (
        "remittance_line_id,remittance_reference,awb,courier_code,remittance_date,cod_collected,freight_fee,cod_fee,other_deductions,net_paid,currency\n"
        "REM-101,REF-01,AWB-101,BLUEDART,2026-10-05,1500.00,100.00,20.00,0.00,1380.00,INR\n"
        "REM-102,REF-01,AWB-102,DELHIVERY,2026-10-06,850.50,80.00,15.00,0.00,755.50,INR\n"
    ).encode("utf-8")
