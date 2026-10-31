# CourierPay

Automated COD Reconciliation and Dispute Assistant.

CourierPay is an automated Cash on Delivery (COD) reconciliation engine that compares e-commerce order records against courier remittance records, identifies discrepancies (shortfalls, overcollections, duplicate lines, and arithmetic mismatches), persists audited investigation results, and orchestrates workflows using n8n.

---

## Architecture & Technology Stack

- **Reconciliation Engine**: Pure Python domain logic with deterministic precedence rules and dual-layer idempotency.
- **REST API**: FastAPI with Pydantic schemas for input validation, ingestion, run execution, and exception queries.
- **Persistence Layer**: PostgreSQL 16 (via Docker Compose on port `5433`) with SQLAlchemy 2.x and Alembic migrations.
- **Workflow Orchestration**: n8n workflows for authenticated CSV import routing, reconciliation runs, and scheduled exception alerting, backed by container network connectivity verification.
- **Test Suite**: Automated tests with pytest (75 passing tests across unit, domain, API, and integration scenarios).

---

## Project Status

- **Milestone 1 (Pure Domain Engine)**: Complete. 16 contract scenarios, idempotency deduplication, status precedence hierarchy, and synthetic sample data generation.
- **Milestone 2 (FastAPI + PostgreSQL Persistence)**: Complete. Database models, Alembic schema migrations (`0001_initial_schema`), transaction-safe batch ingestion, and REST API endpoints.
- **Milestone 2.1 (Summary Metrics Standardization)**: Complete. Reversible migration (`0002_summary_metrics`) standardizing `total_absolute_cod_variance` and `net_cod_gap` with historical data backfill.
- **Milestone 3 (n8n Automation Workflows)**: Implemented and tested. Container connectivity verified, reconciliation runners validated, and scheduled execution with email alerts verified.

---

## Repository Structure

```text
CourierPay/
├── backend/
│   ├── alembic/              # Database migration scripts and versions
│   ├── app/
│   │   ├── api/              # FastAPI router endpoints (health, imports, orders, runs, exceptions)
│   │   ├── db/               # SQLAlchemy ORM models and session management
│   │   ├── schemas/          # Pydantic request and response schemas
│   │   ├── services/         # Business logic for ingestion and reconciliation runs
│   │   ├── deduplicator.py   # Dual-layer duplicate and conflict detection
│   │   ├── reconciler.py     # Deterministic reconciliation engine
│   │   └── validator.py      # CSV validation, SHA-256 hashing, and parsing
│   ├── tests/                # 75 automated pytest test cases
│   ├── alembic.ini           # Alembic migration configuration
│   └── pyproject.toml        # Backend dependencies and pytest settings
├── data/
│   └── sample/               # Deterministic sample datasets and manifest.json
├── docs/
│   ├── data-contract.md      # Complete data contract, statuses, formulas, and SLA rules
│   └── requirements.md       # High-level project requirements and acceptance criteria
├── n8n/
│   └── workflows/            # Exported n8n workflow JSON definitions
├── scripts/
│   └── generate_sample_data.py # Deterministic sample dataset generator
├── docker-compose.yml        # PostgreSQL development database service definition
├── .env.example              # Template environment configuration
└── README.md                 # Project overview and documentation
```

---

## n8n Workflow Automation

The project includes three exported n8n workflows and one container network connectivity verification procedure connecting to CourierPay's REST API:

- **API Connectivity Verification**: Direct readiness audit on `GET /health/ready` to verify container-to-host network routing (executed via CLI / Docker).
- **Reconciliation Runner** ([`02_reconciliation_runner.json`](file:///C:/Users/mithu/CourierPay/n8n/workflows/02_reconciliation_runner.json)): Manual on-demand reconciliation runner that triggers execution and extracts canonical summary metrics (`total_absolute_cod_variance`, `net_cod_gap`).
- **CSV Import Router** ([`03_csv_import_router.json`](file:///C:/Users/mithu/CourierPay/n8n/workflows/03_csv_import_router.json)): Production-grade authenticated webhook endpoint (`X-CourierPay-Token`) that inspects binary filenames and routes uploads to `/imports/orders` or `/imports/remittances` with idempotency.
- **Scheduled Reconciliation & Exception Alerts** ([`04_scheduled_reconciliation_alerts.json`](file:///C:/Users/mithu/CourierPay/n8n/workflows/04_scheduled_reconciliation_alerts.json)): Daily recurring reconciliation that evaluates order discrepancies, compiles an exception digest, and dispatches email notifications via SMTP.

For detailed node graphs, credential assignment, and post-import configuration instructions, see the complete [n8n Workflow Guide](file:///C:/Users/mithu/CourierPay/docs/n8n-workflows.md).

---

## Getting Started

### 1. Start PostgreSQL Service
```bash
docker compose up -d postgres
```

### 2. Configure Environment & Apply Database Migrations
```bash
# In backend directory
python -m alembic -c backend/alembic.ini upgrade head
```

### 3. Run Automated Tests
```bash
python -m pytest backend/tests
```

### 4. Start FastAPI Application
```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

## Safety Boundaries

- **Synthetic Data**: Uses synthetic datasets for development, testing, and portfolio evaluation.
- **Deterministic Arithmetic**: Explicit Decimal arithmetic with strict SLA and status precedence rules.
- **No Automated Payments**: Generates investigation digests and dispute alerts; does not initiate fund transfers or auto-debits.
- **Zero Committed Secrets**: Secrets and credentials are managed via environment variables and excluded from version control.
