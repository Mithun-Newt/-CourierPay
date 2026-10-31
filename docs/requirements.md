# CourierPay — Requirements

## 1. Problem

An online seller may need to compare expected COD settlements against
courier remittance records. Differences can require manual investigation.

## 2. Project objective

Build a testable application that imports order and settlement records,
matches related transactions, classifies discrepancies, and produces
an investigation report.

## 3. Initial scope

- CSV-based data import.
- Input validation and duplicate detection.
- Shipment and settlement matching.
- Detection of missing, unmatched and inconsistent records.
- Persistent results and investigation history.
- Automated workflow orchestration with n8n.
- Human-reviewed reports and dispute-message drafts.
- Automated tests and Docker-based deployment.

## 4. Data policy

Use synthetic records for development and evaluation. Do not represent
synthetic results as evidence of real-world business impact.

## 5. Engineering requirements

- Financial calculations must be deterministic and tested.
- Repeated imports must not silently duplicate transactions.
- Invalid inputs must produce understandable errors.
- Failed workflow executions must be observable.
- Secrets must not be committed to Git.
- Important investigation actions must be auditable.

## 6. Explicit exclusions from the initial version

- Live courier API integrations.
- Live accounting-system integrations.
- Automated payments or refunds.
- Automatically sending dispute messages.
- Claims of verified business savings without real evaluation.

## 7. Acceptance criteria

The project is complete when the documented workflow can be run,
known test cases produce the expected classifications, results persist,
the application starts through Docker Compose, and the repository
includes reproducible setup and evaluation instructions.

The exact CSV schema and reconciliation rules will be defined before
implementation begins.
