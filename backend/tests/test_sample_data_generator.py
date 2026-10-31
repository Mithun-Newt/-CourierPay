"""Tests for synthetic sample data generator determinism and manifest validation."""

from datetime import date
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.csv_loader import execute_reconciliation
from app.models import OrderStatus
from app.validator import compute_file_sha256
from scripts.generate_sample_data import generate_sample_datasets


class TestSampleDataGenerator:
    """Test sample data generator for determinism, manifest schema, and reconciliation consistency."""

    def test_generator_creates_files_and_manifest_structure(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            orders_f, rem_f, manifest_f = generate_sample_datasets(output_dir=tmp_path)

            assert orders_f.exists()
            assert rem_f.exists()
            assert manifest_f.exists()

            with open(manifest_f, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)

            meta = manifest_data["metadata"]
            assert meta["seed"] == 42
            assert meta["total_contract_scenarios"] == 16
            assert meta["total_csv_scenarios"] == 14
            assert meta["total_orders"] == 13
            assert meta["total_remittance_rows"] == 15
            assert "Scenarios 12" in meta["dataset_scope_note"]
            assert "16" in meta["dataset_scope_note"]

            # Validate remittance row manifest occurrences
            row_manifest = manifest_data["remittance_row_manifest"]
            assert len(row_manifest) == 15

            # Every row occurrence has required fields and unique index
            data_indices = [entry["data_row_index"] for entry in row_manifest]
            assert data_indices == list(range(1, 16))

            csv_lines = [entry["csv_line_number"] for entry in row_manifest]
            assert csv_lines == list(range(2, 17))

    def test_manifest_occurrence_level_dispositions_and_financial_rules(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            _, _, manifest_f = generate_sample_datasets(output_dir=tmp_path)

            with open(manifest_f, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)

            row_manifest = manifest_data["remittance_row_manifest"]
            by_line_id: dict[str, list[dict]] = {}
            for entry in row_manifest:
                by_line_id.setdefault(entry["remittance_line_id"], []).append(entry)

            # 1. Negative fee row (REM-013)
            assert "REM-013" in by_line_id
            neg_entries = by_line_id["REM-013"]
            assert len(neg_entries) == 1
            neg_entry = neg_entries[0]
            assert neg_entry["expected_disposition"] == "rejected_validation"
            assert "NEGATIVE_AMOUNT_ERROR" in neg_entry["expected_error_codes"]
            assert neg_entry["contributes_to_cod_total"] is False
            assert neg_entry["contributed_amount"] == "0.00"

            # 2. Identical duplicate lines (REM-DUP-01): exactly 1 accepted, 1 quarantined
            dup_entries = by_line_id["REM-DUP-01"]
            assert len(dup_entries) == 2
            assert dup_entries[0]["occurrence_number"] == 1
            assert dup_entries[0]["expected_disposition"] == "accepted"
            assert dup_entries[0]["contributes_to_cod_total"] is True
            assert dup_entries[0]["contributed_amount"] == "1500.00"

            assert dup_entries[1]["occurrence_number"] == 2
            assert dup_entries[1]["expected_disposition"] == "quarantined_duplicate"
            assert "DUPLICATE_REMITTANCE_LINE" in dup_entries[1]["expected_line_findings"]
            assert dup_entries[1]["contributes_to_cod_total"] is False
            assert dup_entries[1]["contributed_amount"] == "0.00"

            # 3. Conflicting duplicate lines (REM-CONF-01): every occurrence quarantined
            conf_entries = by_line_id["REM-CONF-01"]
            assert len(conf_entries) == 2
            for conf_entry in conf_entries:
                assert conf_entry["expected_disposition"] == "quarantined_conflict"
                assert "CONFLICTING_DUPLICATE_ROW" in conf_entry["expected_line_findings"]
                assert conf_entry["contributes_to_cod_total"] is False
                assert conf_entry["contributed_amount"] == "0.00"

            # 4. Unmatched remittance (REM-009)
            unmatched_entry = by_line_id["REM-009"][0]
            assert "UNMATCHED_REMITTANCE" in unmatched_entry["expected_line_findings"]
            assert unmatched_entry["contributes_to_cod_total"] is False
            assert unmatched_entry["contributed_amount"] == "0.00"

            # 5. Non-delivered RTO remittance (REM-014)
            rto_entry = by_line_id["REM-014"][0]
            assert "UNEXPECTED_REMITTANCE_NON_DELIVERED" in rto_entry["expected_line_findings"]
            assert rto_entry["contributes_to_cod_total"] is False
            assert rto_entry["contributed_amount"] == "0.00"

            # 6. Delivered non-COD remittance (REM-015)
            non_cod_entry = by_line_id["REM-015"][0]
            assert "UNEXPECTED_COD_ON_NON_COD_ORDER" in non_cod_entry["expected_line_findings"]
            assert non_cod_entry["contributes_to_cod_total"] is False
            assert non_cod_entry["contributed_amount"] == "0.00"

    def test_generator_deterministic_repeated_runs(self):
        with tempfile.TemporaryDirectory() as dir1, tempfile.TemporaryDirectory() as dir2:
            o1, r1, m1 = generate_sample_datasets(output_dir=Path(dir1))
            o2, r2, m2 = generate_sample_datasets(output_dir=Path(dir2))

            # Byte-for-byte SHA256 comparison ensures strict determinism
            assert compute_file_sha256(o1) == compute_file_sha256(o2)
            assert compute_file_sha256(r1) == compute_file_sha256(r2)
            assert compute_file_sha256(m1) == compute_file_sha256(m2)

    def test_generated_sample_data_reconciles_against_manifest(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            orders_f, rem_f, manifest_f = generate_sample_datasets(output_dir=tmp_path)

            with open(manifest_f, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)

            as_of = date.fromisoformat(manifest_data["metadata"]["evaluation_as_of_date"])
            summary = execute_reconciliation(orders_f, rem_f, as_of_date=as_of)

            # Map results by order_id
            order_results_by_id = {r.order_id: r for r in summary.order_results}

            # Verify scenarios against manifest
            for sc in manifest_data["scenarios"]:
                order_info = sc["order"]
                if order_info is not None:
                    order_id = order_info["order_id"]
                    expected_status = sc["expected_order_status"]
                    assert order_id in order_results_by_id, f"Order {order_id} missing from results"
                    actual_status = order_results_by_id[order_id].order_status.value
                    assert (
                        actual_status == expected_status
                    ), f"Scenario {sc['scenario_id']} ({sc['name']}): expected {expected_status}, got {actual_status}"

                    # Verify that conflicting duplicate order is marked BLOCKED_BY_INPUT_ISSUE
                    if sc["scenario_id"] == 11:
                        assert order_results_by_id[order_id].order_status == OrderStatus.BLOCKED_BY_INPUT_ISSUE
                        assert order_results_by_id[order_id].total_cod_collected == 0

                    # Verify that negative fee order is marked BLOCKED_BY_INPUT_ISSUE
                    if sc["scenario_id"] == 13:
                        assert order_results_by_id[order_id].order_status == OrderStatus.BLOCKED_BY_INPUT_ISSUE
                        assert order_results_by_id[order_id].total_cod_collected == 0
