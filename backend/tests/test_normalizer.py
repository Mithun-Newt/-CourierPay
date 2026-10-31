"""Unit tests for identifier normalization and validation."""

import pytest
from app.models import IngestionErrorCode
from app.normalizer import NormalizationError, normalize_identifier, normalize_matching_key


class TestNormalizer:
    """Test normalization rules according to Section 3.1 of data contract."""

    def test_trimming_and_uppercasing(self):
        assert normalize_identifier("  bluedart  ") == "BLUEDART"
        assert normalize_identifier("\tdelhivery\n") == "DELHIVERY"
        assert normalize_identifier("ekart") == "EKART"

    def test_preserves_leading_zeros_and_hyphens(self):
        assert normalize_identifier("001234") == "001234"
        assert normalize_identifier("000-456-ABC") == "000-456-ABC"
        assert normalize_identifier("BD-1004") == "BD-1004"

    def test_rejects_empty_and_whitespace_only(self):
        with pytest.raises(NormalizationError) as exc:
            normalize_identifier("")
        assert exc.value.code == IngestionErrorCode.INVALID_IDENTIFIER_FORMAT

        with pytest.raises(NormalizationError) as exc:
            normalize_identifier("   ")
        assert exc.value.code == IngestionErrorCode.INVALID_IDENTIFIER_FORMAT

        with pytest.raises(NormalizationError) as exc:
            normalize_identifier(None)
        assert exc.value.code == IngestionErrorCode.INVALID_IDENTIFIER_FORMAT

    def test_rejects_internal_whitespace(self):
        with pytest.raises(NormalizationError) as exc:
            normalize_identifier("AWB 1234")
        assert "internal whitespace" in str(exc.value)
        assert exc.value.code == IngestionErrorCode.INVALID_IDENTIFIER_FORMAT

        with pytest.raises(NormalizationError) as exc:
            normalize_identifier("BLUE DART")
        assert "internal whitespace" in str(exc.value)

    def test_rejects_unsupported_characters(self):
        invalid_examples = ["AWB/123", "BD@123", "AWB$99", "AWB_100", "AWB.100", "AWB#1"]
        for raw in invalid_examples:
            with pytest.raises(NormalizationError) as exc:
                normalize_identifier(raw)
            assert exc.value.code == IngestionErrorCode.INVALID_IDENTIFIER_FORMAT

    def test_normalize_matching_key(self):
        courier, awb = normalize_matching_key(" bluedart ", " 00123-abc ")
        assert courier == "BLUEDART"
        assert awb == "00123-ABC"
