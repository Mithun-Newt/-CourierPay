# CourierPay — n8n Workflow Guide

This document describes the workflow architecture, triggers, endpoints, required credentials, import instructions, and post-import configuration for CourierPay's n8n automation suite.

---

## Suite Overview

CourierPay integrates with n8n across three exported workflow templates and one containerized network connectivity verification procedure:

| # | Workflow / Procedure | Artifact | Execution Trigger | Primary API Endpoints | Credentials Required |
| :- | :--- | :--- | :--- | :--- | :--- |
| **—** | **API Connectivity Verification** | CLI / Container execution | Manual CLI / on-demand | `GET /health/ready` | None |
| **02** | **Reconciliation Runner** | `n8n/workflows/02_reconciliation_runner.json` | Manual trigger | `POST /api/v1/reconciliation-runs`<br>`GET /api/v1/reconciliation-runs/{id}` | None |
| **03** | **CSV Import Router** | `n8n/workflows/03_csv_import_router.json` | Webhook (`POST courierpay-import-v1`) | `POST /api/v1/imports/orders`<br>`POST /api/v1/imports/remittances` | Header Auth (`X-CourierPay-Token`) |
| **04** | **Scheduled Alerts** | `n8n/workflows/04_scheduled_reconciliation_alerts.json` | Daily schedule (9:00 AM) / Manual | `POST /api/v1/reconciliation-runs`<br>`GET /api/v1/reconciliation-runs/{id}` | SMTP (Email alerts) |

---

## 1. API Connectivity Verification (CLI / Docker Network)

### Purpose
Verifies that the containerized n8n service can reach the FastAPI backend service over Docker's bridge network (`host.docker.internal:8000`).

### Operation
- **Endpoint**: `http://host.docker.internal:8000/health/ready`
- **Method**: `GET`
- **Expected Status**: `HTTP 200 OK`
- **Response**: `{"status": "ready", "database": "connected"}`

### Verification Procedure (CLI)
Container connectivity is tested directly from within the n8n Docker container:
```bash
docker exec n8n node -e "fetch('http://host.docker.internal:8000/health/ready').then(r => r.json()).then(console.log).catch(console.error)"
```

### Standalone n8n Workflow (Optional)
If a persistent GUI workflow is desired in n8n in the future, it can be created directly in the n8n UI canvas without requiring an export file:
1. Create a new workflow in n8n and add a **Manual Trigger** node.
2. Connect it to an **HTTP Request** node configured with:
   - Method: `GET`
   - URL: `http://host.docker.internal:8000/health/ready`
3. Execute the workflow to confirm `200 OK` readiness directly inside the canvas.

---

## 2. Reconciliation Runner (`02_reconciliation_runner.json`)

### Purpose
Executes on-demand deterministic reconciliation runs for a specific evaluation date (`as_of_date`), polls the created run's details, verifies completion status, and formats clean summary metrics.

### Key Nodes
1. **When clicking ‘Execute workflow’**: Manual start trigger.
2. **HTTP Request**: Dispatches `POST http://host.docker.internal:8000/api/v1/reconciliation-runs` with payload `{"as_of_date": "YYYY-MM-DD"}`.
3. **HTTP Request1**: Dispatches `GET http://host.docker.internal:8000/api/v1/reconciliation-runs/{{$json.run_id}}`.
4. **If**: Verifies `status === 'COMPLETED'`.
5. **Format Success Summary**: Maps canonical financial and operational metrics:
   - `total_orders`: `{{ $json.total_orders_evaluated }}`
   - `settled_orders`: `{{ $json.settled_orders_count }}`
   - `discrepant_orders`: `{{ $json.discrepant_orders_count }}`
   - `expected_cod`: `{{ $json.total_expected_cod }}`
   - `collected_cod`: `{{ $json.total_collected_cod }}`
   - `absolute_cod_variance`: `{{ $json.total_absolute_cod_variance }}`
   - `net_cod_gap`: `{{ $json.net_cod_gap }}`
6. **Error Handlers**: Captures network, schema, or status errors and returns structured diagnostic JSON.

### Required Credentials
- **None**. Communicates directly with the backend REST API.

### Post-Import Configuration
- Open the first **HTTP Request** node.
- Update `"as_of_date"` in the JSON body to the target reconciliation date (e.g. `"2026-10-26"`).

---

## 3. CSV Import Router (`03_csv_import_router.json`)

### Purpose
Provides a secure webhook endpoint for uploading CSV batches. Inspects binary filenames to route files automatically to either `/api/v1/imports/orders` or `/api/v1/imports/remittances`, sanitizes request metadata, and returns clean HTTP responses to upload callers.

### Key Nodes
1. **CourierPay Upload Webhook**: Listens on `POST /webhook/courierpay-import-v1` with Header Authentication enabled.
2. **Sanitize Request Metadata**: Strips incoming authorization headers before forwarding binary payloads downstream, preventing credential leakage.
3. **Is Orders CSV? / Is Remittances CSV?**: Evaluates binary metadata (`$binary.data0.fileName`) for keywords `orders` or `remittances`.
4. **Import Orders API / Import Remittances API**: Posts multipart form-data to `http://host.docker.internal:8000/api/v1/imports/orders` or `/remittances` with field name `file`.
5. **Format Import Results / Errors**: Formats structured JSON responses matching upstream status codes:
   - `HTTP 201`: Successful or partial-quarantine ingestion.
   - `HTTP 409`: Duplicate file rejected idempotently (`DUPLICATE_FILE`).
   - `HTTP 400`: Malformed CSV structure or headers (`INVALID_CSV`).
   - `HTTP 400`: Unsupported filename (`UNSUPPORTED_FILENAME`).
6. **Respond to Upload Caller**: Delivers status codes and response bodies back to the client.

### Required Credentials
- **Header Auth Credential**: Used to protect the webhook endpoint from unauthorized callers. The verified authentication header name is `X-CourierPay-Token`.

### Post-Import Configuration
1. In n8n, navigate to **Credentials** $\to$ **New** $\to$ **Header Auth**.
2. Set the header name to `X-CourierPay-Token` and enter your secure secret token value.
3. Open the **CourierPay Upload Webhook** node, select **Header Auth**, and assign your created credential.
4. Note the webhook URL (Production / Test) for calling systems.
5. Example caller upload with authentication:
   ```bash
   curl -X POST "http://localhost:5678/webhook-test/courierpay-import-v1" \
     -H "X-CourierPay-Token: <your-token>" \
     -F "data0=@data/sample/webhook_test_orders.csv"
   ```

---

## 4. Scheduled Reconciliation & Exception Alerts (`04_scheduled_reconciliation_alerts.json`)

### Purpose
Automates daily morning reconciliation (default: 9:00 AM IST), checks if any evaluated orders have discrepancies or breaches, constructs an exception alert digest, and sends alert notifications via email.

### Key Nodes
1. **Daily Schedule Trigger**: Recurring cron trigger (e.g. daily at 09:00 Asia/Kolkata).
2. **Manual Test Trigger**: Allows manual testing without waiting for scheduled trigger time.
3. **Build Evaluation Date**: Generates current ISO date `YYYY-MM-DD`.
4. **Create Reconciliation Run / Get Reconciliation Details**: Triggers and queries the reconciliation run.
5. **Any Discrepant Orders?**: Checks if `discrepant_orders_count > 0`.
6. **Build Exception Digest**: Formats summary totals, breakdown of discrepant order statuses, and investigation next-steps.
7. **No Exceptions Summary**: Formats a zero-exception audit record (skips email sending if all orders settled).
8. **Build Create/Get Run Failure Alert**: Formats high-priority diagnostic alerts if the API or PostgreSQL database is unreachable.
9. **Send Email Alert**: Sends email notifications via SMTP.
10. **Log Email Delivery Failure**: Captures SMTP delivery failures for monitoring.

### Required Credentials
- **SMTP Account Credential**: Standard SMTP host, port, username, and password (e.g., Gmail with App Password, AWS SES, or corporate SMTP relay).

### Post-Import Configuration
1. In n8n, navigate to **Credentials** $\to$ **New** $\to$ **SMTP**.
2. Configure your SMTP host, port, authentication credentials, and TLS settings.
3. Open the **Send Email Alert** node:
   - Assign your SMTP credential.
   - Replace placeholder email addresses:
     - `fromEmail`: Set to your verified sender address (e.g. `reconciliation@yourdomain.com`).
     - `toEmail`: Set to your operational recipient address (e.g. `finance-alerts@yourdomain.com`).
4. Review the recurrence schedule in **Daily Schedule Trigger** (adjust timezone or execution hour if necessary).
5. Toggle the workflow to **Active**.

---

## How to Import Workflows into n8n

1. Open the n8n web interface (default: `http://localhost:5678`).
2. In the left navigation menu, click **Workflows**.
3. In the top right corner, click the **Add workflow** button or click the `...` menu and select **Import from File**.
4. Select the desired workflow JSON file from `n8n/workflows/`:
   - `02_reconciliation_runner.json`
   - `03_csv_import_router.json`
   - `04_scheduled_reconciliation_alerts.json`
5. Follow the **Post-Import Configuration** steps above to attach credentials and verify endpoints.
6. Click **Save** (and toggle **Active** if configuring automated triggers).
