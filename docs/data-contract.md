# CourierPay — Data Contract & Reconciliation Specification (MVP 1)

**Document Status**: Implemented & Verified Specification<br>
**Target Milestone**: MVP 1 (Domain Engine) & Milestone 2/2.1 (FastAPI, PostgreSQL Persistence & Standardized Metrics)

---

## 1. Scope, Purpose & Conceptual Boundaries

The purpose of this specification is to define the exact data schemas, field types, normalization logic, deterministic arithmetic formulas, status precedence rules, discrepancy findings, and ingestion safety guarantees for CourierPay.

To maintain engineering clarity and portfolio rigor, the following distinctions are strictly established:

### 1.1 Implementation Status & Specification Baseline
- **Implementation Status**: The domain models, validation rules, deterministic reconciliation arithmetic, status precedence rules, and persistence layer detailed in this specification are fully implemented and verified with FastAPI, PostgreSQL 16 (Alembic revisions `0001_initial_schema`, `0002_summary_metrics`), n8n workflows, and 75 passing automated tests.
- **Contract Authority**: All schemas, validation rules, mathematical formulas, state machine precedence rules, and discrepancy findings detailed herein serve as the authoritative reference governing CourierPay's reconciliation behavior and acceptance test suite.

### 1.2 Configurable Prototype Assumptions vs. Universal Logistics Realities
- **Configurable Prototype Assumptions**:
  - The standard settlement SLA is configured as **7 calendar days** following `delivery_date`.
  - The default net remittance arithmetic tolerance is configured as **₹0.01**.
  - Currency is strictly `INR` (Indian Rupee).
  - These values are explicit prototype parameters designed for deterministic testing and reproducible evaluation.
- **Universal Logistics Realities**: Commercial courier partners (e.g., Blue Dart, Delhivery, Ekart) operate under bespoke commercial service agreements featuring variable settlement cycles (e.g., T+2, weekly consolidated remittances, bi-monthly disbursements), banking-day holiday adjustments, and complex GST surcharges. Multi-tier SLA schedules and courier-specific calendars will be introduced in subsequent phases.

### 1.3 Arithmetic Consistency vs. Actual Fee Correctness
- **Arithmetic Consistency (Scope of MVP 1)**: Verifies that within an individual remittance line:
  $$\text{calculated\_net} = \text{cod\_collected} - \text{freight\_fee} - \text{cod\_fee} - \text{other\_deductions}$$
  and that $|\text{calculated\_net} - \text{net\_paid}| \le \text{tolerance}$.
- **Actual Fee Correctness (Explicitly Deferred)**: Verifying whether courier freight charges conform to contractual weight slabs (chargeable vs. dead weight), regional logistics zones, or negotiated COD collection fee tiers is **strictly deferred**. MVP 1 validates mathematical balance, but does not claim to detect commercial rate-card overbilling without an independent rate engine.

### 1.4 Architecture Layers: Ingestion Validation, Order Status, and Line Findings
- **Layer 1: Ingestion Validation Errors**: Syntactic failures, schema mismatches, negative fee values, or malformed delimiters. Violating records are rejected or quarantined at the ingestion boundary before reconciliation.
- **Layer 2: Primary Order Status**: Exactly one mutually exclusive reconciliation state assigned to an order following a deterministic evaluation hierarchy.
- **Layer 3: Line-Level Findings**: Discrete granular findings attached to individual remittance lines (e.g., arithmetic mismatch, unexpected collection, duplicate line identity). An order may be linked to multiple remittance lines exhibiting distinct findings.

---

## 2. Input Data Contracts

All input files are standard RFC 4180 CSV files encoded in UTF-8. Financial amounts are formatted with two decimal places. In Python, all monetary calculations **MUST** use `decimal.Decimal` (binary floating-point `float` is strictly prohibited). In PostgreSQL, amounts are stored as `NUMERIC(12, 2)` or integer paise.

### 2.1 E-Commerce Order Records (`orders.csv`)

Represents internal merchant order and fulfillment records exported from the merchant Order Management System (OMS).

| Field Name | Type | Nullable | Constraints / Format | Description | Example |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `order_id` | String | No | Non-empty, max 64 chars, ASCII | Unique merchant order identifier | `ORD-2026-001` |
| `awb` | String | No | Non-empty, regex `^[A-Z0-9-]+$` | Air Waybill / Tracking number | `BD100458921` |
| `courier_code` | String | No | Non-empty, regex `^[A-Z0-9-]+$` | Standardized courier identifier | `BLUEDART` |
| `order_date` | Date | No | ISO 8601 (`YYYY-MM-DD`) | Date order was placed | `2026-10-01` |
| `shipment_status` | String | No | Enum: `DELIVERED`, `IN_TRANSIT`, `RTO`, `CANCELLED` | Current fulfillment status | `DELIVERED` |
| `delivery_date` | Date | Yes | ISO 8601 (`YYYY-MM-DD`) | Mandatory if `DELIVERED`; null otherwise | `2026-10-05` |
| `cod_amount` | Decimal | No | $\ge 0.00$, 2 decimal places | Original expected COD collection | `1499.00` |
| `currency` | String | No | ISO 4217, strictly `INR` | Transaction currency | `INR` |

#### Constraints & Semantics for Orders:
1. **COD Amount Semantics**: `cod_amount` represents the original COD value expected at order creation. Non-delivered shipments (`IN_TRANSIT`, `RTO`, `CANCELLED`) **retain their original `cod_amount`**; they are excluded from normal COD settlement evaluation via order status classification rather than artificially modifying historical data.
2. **Order Uniqueness**: `order_id` must be unique across the orders dataset. Furthermore, the normalized pair `(courier_code, awb)` must be unique across active orders. Any duplicate raises a `DUPLICATE_ORDER_IDENTITY` input error.
3. **Delivery Date Rules**: If `shipment_status == 'DELIVERED'`, `delivery_date` is mandatory and must satisfy $\text{delivery\_date} \ge \text{order\_date}$. If `shipment_status != 'DELIVERED'`, `delivery_date` must be empty/null.

---

### 2.2 Courier Remittance Records (`remittances.csv`)

Represents settlement line items issued by logistics carriers accompanying electronic bank disbursements.

| Field Name | Type | Nullable | Constraints / Format | Description | Example |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `remittance_line_id` | String | No | Non-empty, max 64 chars, ASCII | Unique statement line identifier | `REM-LINE-8842` |
| `remittance_reference` | String | No | Non-empty, max 64 chars | Settlement payout / UTR batch reference | `BD-PAY-20261010` |
| `awb` | String | No | Non-empty, regex `^[A-Z0-9-]+$` | Air Waybill / Tracking number | `BD100458921` |
| `courier_code` | String | No | Non-empty, regex `^[A-Z0-9-]+$` | Courier carrier code | `BLUEDART` |
| `remittance_date` | Date | No | ISO 8601 (`YYYY-MM-DD`) | Date of bank remittance issuance | `2026-10-10` |
| `cod_collected` | Decimal | No | $\ge 0.00$, 2 decimal places | Cash collected from consignee | `1499.00` |
| `freight_fee` | Decimal | No | $\ge 0.00$, 2 decimal places | Transportation deduction | `85.00` |
| `cod_fee` | Decimal | No | $\ge 0.00$, 2 decimal places | Cash-handling fee deduction | `30.00` |
| `other_deductions` | Decimal | No | $\ge 0.00$, 2 decimal places | Fuel surcharge, tax, or RTO charge | `15.00` |
| `net_paid` | Decimal | No | Signed Decimal, 2 decimal places | Net amount credited to merchant | `1369.00` |
| `currency` | String | No | ISO 4217, strictly `INR` | Settlement currency | `INR` |

#### Constraints & Semantics for Remittances:
1. **Fee Component Non-Negativity**: All fee components (`cod_collected`, `freight_fee`, `cod_fee`, `other_deductions`) **must be $\ge 0.00$**. Negative fee components are rejected as `NEGATIVE_AMOUNT_ERROR`.
2. **Signed Net Paid**: `net_paid` is a signed value. It may be negative if deductions exceed collections (e.g., an RTO return billing freight charges with zero COD collected).
3. **Currency Invariant**: `currency` must strictly equal `INR`. Any variation is rejected as `CURRENCY_MISMATCH_ERROR`.

---

## 3. Normalization, Matching & Cardinality Rules

### 3.1 Normalization Protocol
To guarantee deterministic matching across disparate systems:
1. **Trimming**: Strip all leading and trailing ASCII whitespace characters (`.strip()`).
2. **Casing**: Transform all alphabetical characters to uppercase ASCII (`.upper()`).
3. **Character Set**: Both normalized `courier_code` and normalized `awb` must match `^[A-Z0-9-]+$`.
4. **Structural Preservation**: Leading zeros (e.g., `004589`) and internal hyphens (e.g., `BD-1004`) **must be preserved**.
5. **Rejection Criteria**: If an identifier is empty, contains whitespace after trimming, or contains unsupported characters (e.g., `/`, `@`, `$`, `_`), it fails normalization with `INVALID_IDENTIFIER_FORMAT`.

### 3.2 Canonical Matching Key
Shipments are associated using the normalized composite tuple:
$$\text{Matching Key} = (\text{normalized\_courier\_code}, \text{normalized\_awb})$$

Direct `order_id` matching is not used as courier settlement files reference shipments exclusively via AWB.

### 3.3 Cardinality
- **Orders**: Exactly **1** order record per `(courier_code, awb)`.
- **Remittances**: **1-to-N** relationship. Multiple distinct, accepted remittance lines may link to a single order. This explicitly supports legitimate **partial remittances** and staged settlements.

---

## 4. Ingestion Safety, Duplicate Handling & Idempotency

CourierPay employs dual-layer idempotency to prevent duplicate files or rows from corrupting financial totals:

```
[Incoming CSV File]
        │
        ▼
[Compute File SHA-256 Digest]
        │
        ├──► Digest exists in import_batches ──► Abort File: REPEATED_FILE_UPLOAD
        ▼
[Parse & Validate CSV Schema/Headers]
        │
        ├──► Headers missing / bad structure ──► Abort Batch: MALFORMED_CSV_STRUCTURE
        ▼
[Row-by-Row Staging & Deduplication]
        │
        ├──► Negative amount / bad date ───────► Quarantine Row (Input Error)
        │                                         └──► If AWB matches order: Mark order BLOCKED_BY_INPUT_ISSUE
        ├──► Duplicate remittance_line_id
        │         ├── Identical payload ───────► Accept 1st copy; Quarantine 2nd as DUPLICATE_REMITTANCE_LINE
        │         ├── Conflicting in batch ────► Quarantine ALL instances as CONFLICTING_DUPLICATE_ROW
        │         └── Conflicts with DB ───────► Preserve DB; Quarantine new as CONFLICTING_DUPLICATE_ROW
        ▼
[Deterministic Reconciliation Engine]
        │
        └──► Aggregate ONLY accepted, valid lines into ValidLines(awb)
```

### 4.1 Normalized Remittance Payload
The **normalized payload** of a remittance row comprises the 11-tuple of normalized field values:
$$\text{Payload} = (\text{line\_id}, \text{reference}, \text{awb}, \text{courier}, \text{date}, \text{collected}, \text{freight}, \text{cod\_fee}, \text{deductions}, \text{net\_paid}, \text{currency})$$

### 4.2 Deterministic Duplicate Resolution Rules
1. **Identical Duplicates**:
   - Two or more rows exhibit the same `remittance_line_id` and **identical** normalized payloads.
   - *Action*: Ingest one instance as valid. Quarantine subsequent occurrences in `import_quarantine`, assign finding `DUPLICATE_REMITTANCE_LINE`, and log the event. Quarantined copies are strictly excluded from financial aggregation.
2. **Conflicting Duplicate Rows Within the Same Batch**:
   - Two or more rows exhibit the same `remittance_line_id` but **different** normalized payloads within the same file.
   - *Action*: **Quarantine every occurrence** of that ID in the batch. Do not arbitrarily pick the first occurrence. Assign finding `CONFLICTING_DUPLICATE_ROW` to all instances. Exclude all instances from financial aggregation. If the AWB matches an order, set the primary order status to `BLOCKED_BY_INPUT_ISSUE`.
3. **Conflicting Duplicate Row Against Previously Ingested Database Record**:
   - An incoming row has a `remittance_line_id` matching an already committed database record, but its normalized payload differs.
   - *Action*: Preserve the committed database record untouched. Quarantine the incoming conflicting row with finding `CONFLICTING_DUPLICATE_ROW`. Exclude the incoming row from financial aggregation. Set the affected order status to `BLOCKED_BY_INPUT_ISSUE` pending human investigation.

### 4.3 Ingestion Failure Isolation
- **Whole-Batch Abort**: If the CSV header is malformed, column counts do not match, or delimiter parsing fails, reject the entire file with `MALFORMED_CSV_STRUCTURE`. Do not partially import unverified files.
- **Order Protection Against False Missing Remittance**: If a row fails validation (e.g., negative amount, unparseable date) but possesses a valid `(courier_code, awb)` matching an order, that order **must not be classified as `MISSING_REMITTANCE`**. It is classified as `BLOCKED_BY_INPUT_ISSUE` because potentially relevant financial data arrived but could not be safely parsed.

---

## 5. Calculations, Formulas & SLA Boundaries

### 5.1 Remittance Line Arithmetic Verification
For every valid remittance line:
$$\text{calculated\_net} = \text{cod\_collected} - \text{freight\_fee} - \text{cod\_fee} - \text{other\_deductions}$$
$$\Delta_{\text{net}} = |\text{calculated\_net} - \text{net\_paid}|$$

- If $\Delta_{\text{net}} > \text{tolerance}$ (default $\text{tolerance} = \text{Decimal}("0.01")$):
  - Assign line-level finding **`SETTLEMENT_ARITHMETIC_MISMATCH`**.
  - Retain the observed figures for audit and investigation.
  - An order associated with this line **cannot be marked `SETTLED`**; it transitions to `BLOCKED_BY_LINE_DISCREPANCY`.

### 5.2 Aggregated Order-Level Settlement Calculation
Let $\text{ValidLines}(\text{awb})$ be the set of accepted, non-quarantined remittance lines matching an order's `(courier_code, awb)`:
$$\text{total\_cod\_collected} = \sum_{i \in \text{ValidLines}(\text{awb})} \text{line}_i.\text{cod\_collected}$$
$$\Delta_{\text{cod}} = \text{total\_cod\_collected} - \text{order}.\text{cod\_amount}$$

- Quarantined duplicate lines, conflicting rows, and unparseable rows contribute ₹0.00 to $\text{total\_cod\_collected}$.

### 5.3 Seven-Calendar-Day Settlement SLA Boundary
For an eligible `DELIVERED` order with `cod_amount > 0.00`:
$$\text{settlement\_deadline} = \text{order}.\text{delivery\_date} + 7\text{ calendar days}$$

Let $\text{as\_of\_date}$ be the evaluation execution date (`YYYY-MM-DD`):
- **Within SLA**: $\text{as\_of\_date} \le \text{settlement\_deadline}$. The order is within the allowed settlement window through 23:59:59 of the deadline date.
- **Overdue / Expired SLA**: $\text{as\_of\_date} > \text{settlement\_deadline}$. The order becomes overdue on calendar day 8 following delivery.

### 5.4 Run-Level Summary Metrics & Aggregation Scope

Reconciliation runs produce canonical aggregate metrics that summarize financial totals across all evaluated orders.

#### Canonical Aggregate Formulas
For a given reconciliation run evaluating order results $\mathcal{R} = \{r_1, r_2, \dots, r_n\}$:

1. **Total Expected COD**:
   $$\text{total\_expected\_cod} = \sum_{r \in \mathcal{R}} r.\text{expected\_cod}$$

2. **Total Collected COD**:
   $$\text{total\_collected\_cod} = \sum_{r \in \mathcal{R}} r.\text{total\_cod\_collected}$$

3. **Total Absolute COD Variance (`total_absolute_cod_variance`)**:
   $$\text{total\_absolute\_cod\_variance} = \sum_{r \in \mathcal{R}} |r.\text{cod\_difference}| = \sum_{r \in \mathcal{R}} |r.\text{total\_cod\_collected} - r.\text{expected\_cod}|$$
   - *Definition*: The gross sum of all order-level monetary deviations. Undercollections (cash shortfalls) and overcollections (cash surpluses) are summed in absolute value without netting against each other. This metric measures the total volume of funds in operational dispute.

4. **Net COD Gap (`net_cod_gap`)**:
   $$\text{net\_cod\_gap} = \text{total\_expected\_cod} - \text{total\_collected\_cod}$$
   - *Definition*: The signed aggregate cash deficit between expected COD and collected COD.
   - $\text{net\_cod\_gap} > 0$: Net shortfall (couriers collected/remitted less than expected).
   - $\text{net\_cod\_gap} < 0$: Net surplus (couriers collected/remitted more than expected).
   - $\text{net\_cod\_gap} = 0$: Aggregate balance.

#### Aggregation Scope Disclosures
- **Evaluated Orders Scope**: All orders present in the database at execution time form $\mathcal{R}$ and contribute to aggregate totals.
- **Excluded Orders Contribution**:
  - `EXCLUDED_NON_DELIVERED` (e.g., RTO): Contributes order `cod_amount` to $\text{total\_expected\_cod}$ and any matched remittances to $\text{total\_collected\_cod}$.
  - `EXCLUDED_NON_COD`: Contributes ₹0.00 to $\text{total\_expected\_cod}$. If an unexpected remittance is collected on a non-COD order (e.g., ₹500.00), it contributes to $\text{total\_collected\_cod}$, generating ₹500.00 in $\text{total\_absolute\_cod\_variance}$ and -₹500.00 in $\text{net\_cod\_gap}$.
- **Unmatched Remittances**: Remittance lines referencing non-existent orders (`LineFinding.UNMATCHED_REMITTANCE`) do not belong to any order in $\mathcal{R}$ and are excluded from order-level COD totals; they are tracked and audited separately in `unmatched_remittances`.
- **Quarantined Rows**: Duplicate, conflicting, or malformed remittance lines contribute ₹0.00 to $\text{total\_collected\_cod}$.
- **Operational Boundary**: These aggregate metrics are operational variance indicators across ingested batches. They do not constitute confirmed outstanding legal liabilities, guaranteed collectible amounts, or finalized tax/accounting balances.

---

## 6. Primary Order Statuses vs. Line-Level Findings

Reconciliation separates the **Primary Order Status** (an order-level state) from **Line-Level Findings** (findings on remittance lines).

### 6.1 Primary Order Status Precedence
When evaluating an order, apply the following deterministic hierarchy in top-down order. The first matching condition establishes the primary order status:

```
                                [Evaluate Order]
                                        │
        ┌───────────────────────────────┴───────────────────────────────┐
        ▼                                                               ▼
[shipment_status != DELIVERED]                               [shipment_status == DELIVERED]
        │                                                               │
        ▼                                               ┌───────────────┴───────────────┐
EXCLUDED_NON_DELIVERED                                  ▼                               ▼
                                               [cod_amount == 0.00]           [cod_amount > 0.00]
                                                        │                               │
                                                        ▼                               ▼
                                                 EXCLUDED_NON_COD            [Any rejected/conflicting
                                                                              lines linked to AWB?]
                                                                                        │
                                                                   ┌────────────────────┴────────────────────┐
                                                                   ▼                                         ▼
                                                                 [Yes]                                      [No]
                                                                   │                                         │
                                                        BLOCKED_BY_INPUT_ISSUE             [Any accepted lines have
                                                                                            arithmetic mismatch?]
                                                                                                     │
                                                                                ┌────────────────────┴────────────────────┐
                                                                                ▼                                         ▼
                                                                              [Yes]                                      [No]
                                                                                │                                         │
                                                                   BLOCKED_BY_LINE_DISCREPANCY                     [Count(ValidLines)]
                                                                                                                          │
                                                                                     ┌────────────────────────────────────┴────────────────────────────────────┐
                                                                                     ▼                                                                         ▼
                                                                                  [Zero]                                                                 [>= 1 Lines]
                                                                                     │                                                                         │
                                                                         ┌───────────┴───────────┐                             ┌───────────────────────────────┼───────────────────────────────┐
                                                                         ▼                       ▼                             ▼                               ▼                               ▼
                                                               [Within SLA]                [Past SLA]             [total > expected + tol]           [|total - expected| <= tol]     [total < expected - tol]
                                                                         │                       │                             │                               │                               │
                                                                AWAITING_REMITTANCE     MISSING_REMITTANCE              OVERCOLLECTED_COD                   SETTLED                            │
                                                                                                                                                                                ┌──────────────┴──────────────┐
                                                                                                                                                                                ▼                             ▼
                                                                                                                                                                          [Within SLA]                    [Past SLA]
                                                                                                                                                                                │                             │
                                                                                                                                                                  PARTIALLY_SETTLED_WITHIN_SLA        UNDERCOLLECTED_COD
```

#### Complete Status Definitions:
1. **`EXCLUDED_NON_DELIVERED`**: Order `shipment_status` is `IN_TRANSIT`, `RTO`, or `CANCELLED`. Excluded from standard COD settlement reconciliation.
2. **`EXCLUDED_NON_COD`**: Order `shipment_status == 'DELIVERED'` and `cod_amount == 0.00` (e.g., prepaid order). Excluded from COD collection tracking.
3. **`BLOCKED_BY_INPUT_ISSUE`**: An invalid, malformed, or conflicting remittance record is associated with the order's `(courier_code, awb)`. Observed figures are preserved, but reconciliation is blocked pending data resolution.
4. **`BLOCKED_BY_LINE_DISCREPANCY`**: At least one accepted remittance line linked to this order has a `SETTLEMENT_ARITHMETIC_MISMATCH`. The order cannot be marked `SETTLED` until the courier billing error is resolved.
5. **`AWAITING_REMITTANCE`**: Eligible `DELIVERED` COD order, zero accepted remittance lines received, zero blocking input issues, and $\text{as\_of\_date} \le \text{settlement\_deadline}$. Normal operational state.
6. **`MISSING_REMITTANCE`**: Eligible `DELIVERED` COD order, zero accepted remittance lines received, zero blocking input issues, and $\text{as\_of\_date} > \text{settlement\_deadline}$. Actionable discrepancy.
7. **`OVERCOLLECTED_COD`**: Eligible `DELIVERED` COD order, $\text{total\_cod\_collected} > \text{order}.\text{cod\_amount} + \text{tolerance}$, valid line arithmetic, and zero blocking input issues. Actionable discrepancy.
8. **`SETTLED`**: Eligible `DELIVERED` COD order, $|\text{total\_cod\_collected} - \text{order}.\text{cod\_amount}| \le \text{tolerance}$, all associated lines have valid arithmetic, and zero blocking input issues. Fully reconciled.
9. **`PARTIALLY_SETTLED_WITHIN_SLA`**: Eligible `DELIVERED` COD order, at least one accepted line received, $\text{total\_cod\_collected} < \text{order}.\text{cod\_amount} - \text{tolerance}$, valid line arithmetic, and $\text{as\_of\_date} \le \text{settlement\_deadline}$. Normal operational state.
10. **`UNDERCOLLECTED_COD`**: Eligible `DELIVERED` COD order, at least one accepted line received, $\text{total\_cod\_collected} < \text{order}.\text{cod\_amount} - \text{tolerance}$, valid line arithmetic, and $\text{as\_of\_date} > \text{settlement\_deadline}$. Actionable discrepancy.

---

### 6.2 Line-Level Findings Matrix

Each remittance line is independently assessed. Multiple findings may attach to an individual line:

| Finding Code | Severity | Trigger Condition | Financial Impact on Order |
| :--- | :--- | :--- | :--- |
| `UNMATCHED_REMITTANCE` | High | Remittance line has no matching order record by `(courier_code, awb)`. | None (No order linked). Quarantined for review. |
| `DUPLICATE_REMITTANCE_LINE` | Medium | Duplicate row with identical payload to an existing/prior line. | Quarantined; does **not** contribute to $\text{total\_cod\_collected}$. |
| `CONFLICTING_DUPLICATE_ROW` | Critical | Duplicate `remittance_line_id` with conflicting payload values. | Quarantined; does **not** contribute to $\text{total\_cod\_collected}$. Blocks order (`BLOCKED_BY_INPUT_ISSUE`). |
| `SETTLEMENT_ARITHMETIC_MISMATCH` | High | Line $|\text{calculated\_net} - \text{net\_paid}| > \text{tolerance}$. | Contributes to observed total, but blocks order (`BLOCKED_BY_LINE_DISCREPANCY`). |
| `UNEXPECTED_REMITTANCE_NON_DELIVERED` | High | Remittance line reports `cod_collected > 0.00` on an `IN_TRANSIT`, `RTO`, or `CANCELLED` order. | Attached to line. Order remains `EXCLUDED_NON_DELIVERED`. |
| `UNEXPECTED_COD_ON_NON_COD_ORDER` | High | Remittance line reports `cod_collected > 0.00` on an order where `cod_amount == 0.00`. | Attached to line. Order remains `EXCLUDED_NON_COD`. |

---

## 7. Complete Acceptance Test Scenarios

The following 16 scenarios define the complete acceptance suite for Milestone 1.<br>
**Global Parameters**: Settlement SLA = 7 calendar days; Default tolerance = ₹0.01; Baseline evaluation `as_of_date` = `2026-10-15` (historical baseline date used for the 16 core acceptance scenarios and deterministic sample dataset; operational development runs evaluate with configured dates such as `2026-10-26`).<br>
Every CSV record contains every mandatory field required by the schema.

---

### Scenario 1: Normal Full Settlement Within SLA (Happy Path)
- **Order Record**:
  - `order_id`: `ORD-001`, `awb`: `AWB1001`, `courier_code`: `BLUEDART`, `order_date`: `2026-10-02`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-06`, `cod_amount`: `1500.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-001`, `remittance_reference`: `REF-BD-101`, `awb`: `AWB1001`, `courier_code`: `BLUEDART`, `remittance_date`: `2026-10-10`, `cod_collected`: `1500.00`, `freight_fee`: `80.00`, `cod_fee`: `30.00`, `other_deductions`: `0.00`, `net_paid`: `1390.00`, `currency`: `INR`
- **Calculations**:
  - Line net: $1500.00 - 80.00 - 30.00 - 0.00 = 1390.00$ ($|1390.00 - 1390.00| \le 0.01$).
  - Order COD balance: $1500.00 - 1500.00 = 0.00$.
- **Expected Results**:
  - **Primary Order Status**: **`SETTLED`**
  - **Line Findings**: None
  - **Contributing Rows**: `REM-001` (₹1500.00)

---

### Scenario 2: Multiple Partial Remittances Summing to Full Settlement
- **Order Record**:
  - `order_id`: `ORD-002`, `awb`: `AWB1002`, `courier_code`: `DELHIVERY`, `order_date`: `2026-10-01`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-05`, `cod_amount`: `2000.00`, `currency`: `INR`
- **Remittance Records**:
  - `remittance_line_id`: `REM-002A`, `remittance_reference`: `REF-DH-201`, `awb`: `AWB1002`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-08`, `cod_collected`: `1200.00`, `freight_fee`: `50.00`, `cod_fee`: `25.00`, `other_deductions`: `0.00`, `net_paid`: `1125.00`, `currency`: `INR`
  - `remittance_line_id`: `REM-002B`, `remittance_reference`: `REF-DH-202`, `awb`: `AWB1002`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-11`, `cod_collected`: `800.00`, `freight_fee`: `0.00`, `cod_fee`: `15.00`, `other_deductions`: `0.00`, `net_paid`: `785.00`, `currency`: `INR`
- **Calculations**:
  - Line A net: $1200.00 - 75.00 = 1125.00$ (Matches `net_paid`).
  - Line B net: $800.00 - 15.00 = 785.00$ (Matches `net_paid`).
  - Total COD: $1200.00 + 800.00 = 2000.00$ ($2000.00 - 2000.00 = 0.00$).
- **Expected Results**:
  - **Primary Order Status**: **`SETTLED`**
  - **Line Findings**: None
  - **Contributing Rows**: `REM-002A` (₹1200.00), `REM-002B` (₹800.00)

---

### Scenario 3: Delivered Order Awaiting Remittance Within SLA
- **Order Record**:
  - `order_id`: `ORD-003`, `awb`: `AWB1003`, `courier_code`: `EKART`, `order_date`: `2026-10-08`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-11`, `cod_amount`: `1200.00`, `currency`: `INR`
- **Remittance Records**: None
- **Calculations**:
  - SLA deadline: $2026\text{-}10\text{-}11 + 7\text{ days} = 2026\text{-}10\text{-}18$.
  - Evaluation date: $2026\text{-}10\text{-}15 \le 2026\text{-}10\text{-}18$.
- **Expected Results**:
  - **Primary Order Status**: **`AWAITING_REMITTANCE`**
  - **Line Findings**: None
  - **Contributing Rows**: None (₹0.00)

---

### Scenario 4: Delivered Order Missing Remittance Beyond SLA
- **Order Record**:
  - `order_id`: `ORD-004`, `awb`: `AWB1004`, `courier_code`: `BLUEDART`, `order_date`: `2026-10-01`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-04`, `cod_amount`: `1850.00`, `currency`: `INR`
- **Remittance Records**: None
- **Calculations**:
  - SLA deadline: $2026\text{-}10\text{-}04 + 7\text{ days} = 2026\text{-}10\text{-}11$.
  - Evaluation date: $2026\text{-}10\text{-}15 > 2026\text{-}10\text{-}11$ (Overdue by 4 days).
- **Expected Results**:
  - **Primary Order Status**: **`MISSING_REMITTANCE`**
  - **Line Findings**: None
  - **Contributing Rows**: None (₹0.00)

---

### Scenario 5: Delivered Order Within SLA With Partial Remittance
- **Order Record**:
  - `order_id`: `ORD-005`, `awb`: `AWB1005`, `courier_code`: `DELHIVERY`, `order_date`: `2026-10-06`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-09`, `cod_amount`: `2500.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-005`, `remittance_reference`: `REF-DH-501`, `awb`: `AWB1005`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-13`, `cod_collected`: `1500.00`, `freight_fee`: `60.00`, `cod_fee`: `25.00`, `other_deductions`: `0.00`, `net_paid`: `1415.00`, `currency`: `INR`
- **Calculations**:
  - Line net: $1500.00 - 85.00 = 1415.00$ (Matches `net_paid`).
  - SLA deadline: $2026\text{-}10\text{-}09 + 7\text{ days} = 2026\text{-}10\text{-}16$. Evaluation date: $2026\text{-}10\text{-}15 \le 2026\text{-}10\text{-}16$.
  - Balance: $1500.00 - 2500.00 = -1000.00$ (Deficit $> 0.01$).
- **Expected Results**:
  - **Primary Order Status**: **`PARTIALLY_SETTLED_WITHIN_SLA`**
  - **Line Findings**: None
  - **Contributing Rows**: `REM-005` (₹1500.00)

---

### Scenario 6: Undercollected COD Beyond SLA
- **Order Record**:
  - `order_id`: `ORD-006`, `awb`: `AWB1006`, `courier_code`: `DELHIVERY`, `order_date`: `2026-10-02`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-05`, `cod_amount`: `3000.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-006`, `remittance_reference`: `REF-DH-601`, `awb`: `AWB1006`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-10`, `cod_collected`: `2500.00`, `freight_fee`: `90.00`, `cod_fee`: `40.00`, `other_deductions`: `0.00`, `net_paid`: `2370.00`, `currency`: `INR`
- **Calculations**:
  - Line net: $2500.00 - 130.00 = 2370.00$ (Matches `net_paid`).
  - SLA deadline: $2026\text{-}10\text{-}05 + 7\text{ days} = 2026\text{-}10\text{-}12$. Evaluation date: $2026\text{-}10\text{-}15 > 2026\text{-}10\text{-}12$.
  - Balance: $2500.00 - 3000.00 = -500.00$ (Deficit $> 0.01$).
- **Expected Results**:
  - **Primary Order Status**: **`UNDERCOLLECTED_COD`**
  - **Line Findings**: None
  - **Contributing Rows**: `REM-006` (₹2500.00)

---

### Scenario 7: Overcollected COD
- **Order Record**:
  - `order_id`: `ORD-007`, `awb`: `AWB1007`, `courier_code`: `EKART`, `order_date`: `2026-10-03`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-07`, `cod_amount`: `800.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-007`, `remittance_reference`: `REF-EK-701`, `awb`: `AWB1007`, `courier_code`: `EKART`, `remittance_date`: `2026-10-11`, `cod_collected`: `950.00`, `freight_fee`: `60.00`, `cod_fee`: `20.00`, `other_deductions`: `0.00`, `net_paid`: `870.00`, `currency`: `INR`
- **Calculations**:
  - Line net: $950.00 - 80.00 = 870.00$ (Matches `net_paid`).
  - Balance: $950.00 - 800.00 = +150.00$ (Surplus $> 0.01$).
- **Expected Results**:
  - **Primary Order Status**: **`OVERCOLLECTED_COD`**
  - **Line Findings**: None
  - **Contributing Rows**: `REM-007` (₹950.00)

---

### Scenario 8: Line Arithmetic Mismatch on Fully Collected Order
- **Order Record**:
  - `order_id`: `ORD-008`, `awb`: `AWB1008`, `courier_code`: `BLUEDART`, `order_date`: `2026-10-02`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-06`, `cod_amount`: `1000.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-008`, `remittance_reference`: `REF-BD-801`, `awb`: `AWB1008`, `courier_code`: `BLUEDART`, `remittance_date`: `2026-10-10`, `cod_collected`: `1000.00`, `freight_fee`: `70.00`, `cod_fee`: `25.00`, `other_deductions`: `0.00`, `net_paid`: `950.00`, `currency`: `INR`
- **Calculations**:
  - Calculated net: $1000.00 - 70.00 - 25.00 = 905.00$.
  - Reported net: $950.00$. Difference: $|905.00 - 950.00| = 45.00 > 0.01$.
- **Expected Results**:
  - **Primary Order Status**: **`BLOCKED_BY_LINE_DISCREPANCY`** (Not marked `SETTLED` due to corrupt arithmetic).
  - **Line Findings**: `REM-008`: **`SETTLEMENT_ARITHMETIC_MISMATCH`**
  - **Contributing Rows**: `REM-008` (₹1000.00 observed, but blocked).

---

### Scenario 9: Unmatched Remittance (Ghost AWB)
- **Order Record**: None exists for `(BLUEDART, AWB9999)`
- **Remittance Record**:
  - `remittance_line_id`: `REM-009`, `remittance_reference`: `REF-BD-901`, `awb`: `AWB9999`, `courier_code`: `BLUEDART`, `remittance_date`: `2026-10-10`, `cod_collected`: `600.00`, `freight_fee`: `40.00`, `cod_fee`: `15.00`, `other_deductions`: `0.00`, `net_paid`: `545.00`, `currency`: `INR`
- **Calculations**: Lookup `(BLUEDART, AWB9999)` in Orders table returns null.
- **Expected Results**:
  - **Primary Order Status**: N/A (No order record)
  - **Line Findings**: `REM-009`: **`UNMATCHED_REMITTANCE`**
  - **Contributing Rows**: Quarantined (₹0.00)

---

### Scenario 10: Identical Duplicate Remittance Line Identity
- **Order Record**:
  - `order_id`: `ORD-010`, `awb`: `AWB1010`, `courier_code`: `DELHIVERY`, `order_date`: `2026-10-02`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-06`, `cod_amount`: `1500.00`, `currency`: `INR`
- **Remittance Records**:
  - Line 1: `remittance_line_id`: `REM-DUP-01`, `remittance_reference`: `REF-DH-1001`, `awb`: `AWB1010`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-10`, `cod_collected`: `1500.00`, `freight_fee`: `80.00`, `cod_fee`: `30.00`, `other_deductions`: `0.00`, `net_paid`: `1390.00`, `currency`: `INR`
  - Line 2: `remittance_line_id`: `REM-DUP-01`, `remittance_reference`: `REF-DH-1001`, `awb`: `AWB1010`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-10`, `cod_collected`: `1500.00`, `freight_fee`: `80.00`, `cod_fee`: `30.00`, `other_deductions`: `0.00`, `net_paid`: `1390.00`, `currency`: `INR`
- **Calculations**:
  - Line 1 accepted as valid.
  - Line 2 matches existing ID and payload: quarantined.
  - Aggregated COD for `AWB1010`: $1500.00$ (Line 2 excluded).
- **Expected Results**:
  - **Primary Order Status**: **`SETTLED`**
  - **Line Findings**: Line 2: **`DUPLICATE_REMITTANCE_LINE`**
  - **Contributing Rows**: Line 1 only (₹1500.00)

---

### Scenario 11: Conflicting Duplicate Line IDs In Same Batch
- **Order Record**:
  - `order_id`: `ORD-011`, `awb`: `AWB1011`, `courier_code`: `DELHIVERY`, `order_date`: `2026-10-02`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-06`, `cod_amount`: `1500.00`, `currency`: `INR`
- **Remittance Records (Same File)**:
  - Row A: `remittance_line_id`: `REM-CONF-01`, `remittance_reference`: `REF-DH-1101`, `awb`: `AWB1011`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-10`, `cod_collected`: `1500.00`, `freight_fee`: `80.00`, `cod_fee`: `30.00`, `other_deductions`: `0.00`, `net_paid`: `1390.00`, `currency`: `INR`
  - Row B: `remittance_line_id`: `REM-CONF-01`, `remittance_reference`: `REF-DH-1101`, `awb`: `AWB1011`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-10`, `cod_collected`: `1200.00`, `freight_fee`: `80.00`, `cod_fee`: `30.00`, `other_deductions`: `0.00`, `net_paid`: `1090.00`, `currency`: `INR`
- **Calculations**:
  - Ingestion detects duplicate `remittance_line_id` with conflicting payloads ($1500.00 \ne 1200.00$).
  - Neither row is arbitrarily chosen; both are quarantined.
- **Expected Results**:
  - **Primary Order Status**: **`BLOCKED_BY_INPUT_ISSUE`**
  - **Line Findings**: Both Row A & Row B: **`CONFLICTING_DUPLICATE_ROW`**
  - **Contributing Rows**: None (Both quarantined, ₹0.00)

---

### Scenario 12: Conflicting Duplicate Line ID Against Committed Database Record
- **Order Record**:
  - `order_id`: `ORD-012`, `awb`: `AWB1012`, `courier_code`: `EKART`, `order_date`: `2026-10-02`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-06`, `cod_amount`: `1000.00`, `currency`: `INR`
- **Existing Committed Record in DB**:
  - `remittance_line_id`: `REM-HIST-01`, `remittance_reference`: `REF-EK-1201`, `awb`: `AWB1012`, `courier_code`: `EKART`, `remittance_date`: `2026-10-09`, `cod_collected`: `1000.00`, `freight_fee`: `60.00`, `cod_fee`: `20.00`, `other_deductions`: `0.00`, `net_paid`: `920.00`, `currency`: `INR`
- **Incoming Record in New Batch**:
  - `remittance_line_id`: `REM-HIST-01`, `remittance_reference`: `REF-EK-1201`, `awb`: `AWB1012`, `courier_code`: `EKART`, `remittance_date`: `2026-10-09`, `cod_collected`: `800.00`, `freight_fee`: `60.00`, `cod_fee`: `20.00`, `other_deductions`: `0.00`, `net_paid`: `720.00`, `currency`: `INR`
- **Calculations**:
  - Incoming row collides with existing committed ID but carries conflicting payload.
  - Database record preserved; new row quarantined.
- **Expected Results**:
  - **Primary Order Status**: **`BLOCKED_BY_INPUT_ISSUE`**
  - **Line Findings**: Incoming row: **`CONFLICTING_DUPLICATE_ROW`**
  - **Contributing Rows**: New row excluded. Order status blocked pending human review.

---

### Scenario 13: Rejected Ingestion Row Linked to Order (Negative Fee)
- **Order Record**:
  - `order_id`: `ORD-013`, `awb`: `AWB1013`, `courier_code`: `DELHIVERY`, `order_date`: `2026-10-01`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-04`, `cod_amount`: `1200.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-013`, `remittance_reference`: `REF-DH-1301`, `awb`: `AWB1013`, `courier_code`: `DELHIVERY`, `remittance_date`: `2026-10-10`, `cod_collected`: `1200.00`, `freight_fee`: `-40.00`, `cod_fee`: `20.00`, `other_deductions`: `0.00`, `net_paid`: `1220.00`, `currency`: `INR`
- **Calculations**:
  - Ingestion validator detects `freight_fee < 0.00`. Row is rejected with `NEGATIVE_AMOUNT_ERROR`.
  - Though deadline has expired ($2026\text{-}10\text{-}04 + 7 = 2026\text{-}10\text{-}11 < 2026\text{-}10\text{-}15$), order **must not be marked `MISSING_REMITTANCE`**.
- **Expected Results**:
  - **Primary Order Status**: **`BLOCKED_BY_INPUT_ISSUE`**
  - **Line Findings**: `REM-013`: Quarantined with Ingestion Error `NEGATIVE_AMOUNT_ERROR`
  - **Contributing Rows**: None (Quarantined, ₹0.00)

---

### Scenario 14: Non-Delivered Order (RTO) With Positive Remitted COD
- **Order Record**:
  - `order_id`: `ORD-014`, `awb`: `AWB1014`, `courier_code`: `BLUEDART`, `order_date`: `2026-10-01`, `shipment_status`: `RTO`, `delivery_date`: null, `cod_amount`: `1200.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-014`, `remittance_reference`: `REF-BD-1401`, `awb`: `AWB1014`, `courier_code`: `BLUEDART`, `remittance_date`: `2026-10-10`, `cod_collected`: `1200.00`, `freight_fee`: `80.00`, `cod_fee`: `30.00`, `other_deductions`: `0.00`, `net_paid`: `1090.00`, `currency`: `INR`
- **Calculations**:
  - Order `shipment_status` is `RTO`. Courier collected ₹1200.00 COD on returned shipment.
- **Expected Results**:
  - **Primary Order Status**: **`EXCLUDED_NON_DELIVERED`**
  - **Line Findings**: `REM-014`: **`UNEXPECTED_REMITTANCE_NON_DELIVERED`**
  - **Contributing Rows**: None (Non-delivered order excluded from standard COD settlement).

---

### Scenario 15: Delivered Non-COD Order With Positive Remitted COD
- **Order Record**:
  - `order_id`: `ORD-015`, `awb`: `AWB1015`, `courier_code`: `EKART`, `order_date`: `2026-10-02`, `shipment_status`: `DELIVERED`, `delivery_date`: `2026-10-06`, `cod_amount`: `0.00`, `currency`: `INR`
- **Remittance Record**:
  - `remittance_line_id`: `REM-015`, `remittance_reference`: `REF-EK-1501`, `awb`: `AWB1015`, `courier_code`: `EKART`, `remittance_date`: `2026-10-10`, `cod_collected`: `500.00`, `freight_fee`: `50.00`, `cod_fee`: `15.00`, `other_deductions`: `0.00`, `net_paid`: `435.00`, `currency`: `INR`
- **Calculations**:
  - Order has `cod_amount == 0.00`, but courier remitted ₹500.00 COD.
- **Expected Results**:
  - **Primary Order Status**: **`EXCLUDED_NON_COD`**
  - **Line Findings**: `REM-015`: **`UNEXPECTED_COD_ON_NON_COD_ORDER`**
  - **Contributing Rows**: None (Non-COD order excluded from standard COD settlement).

---

### Scenario 16: Entire CSV File Malformed Header (Whole-Batch Abort)
- **Input File**: `remittances.csv`
  - Content: Header line is corrupted (`remittance_id,awb,amt,fee` missing mandatory columns).
- **Calculations**:
  - Batch validator detects schema mismatch before staging any rows.
- **Expected Results**:
  - **Batch Ingestion Status**: **`MALFORMED_CSV_STRUCTURE`** (Entire file rejected, transaction rolled back, 0 rows inserted).
  - **Order Impact**: No order statuses updated.

---

## 8. Summary of Deferred Features & Extension Points

The following architectural items remain explicitly identified and intentionally deferred beyond MVP 1:

1. **Commercial Rate-Card Engine**: Automated validation of weight slabs (chargeable weight vs dead weight) and zonal freight rates.
2. **Explicit Final Settlement Indicator**: Support for courier webhook flags indicating that no further remittance lines will be dispatched for an AWB.
3. **Multi-Currency Settlements**: Cross-currency reconciliation and foreign exchange conversion logic.
4. **Automated Carrier Claim Submission**: Direct dispatch of dispute tickets to courier APIs. (MVP 1 generates human-reviewable drafts only).
