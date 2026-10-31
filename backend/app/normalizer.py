"""Identifier normalization and validation rules for CourierPay."""

import re
from app.models import IngestionErrorCode


IDENTIFIER_PATTERN = re.compile(r"^[A-Z0-9-]+$")


class NormalizationError(ValueError):
    """Raised when an identifier fails validation or normalization."""

    def __init__(self, message: str, code: IngestionErrorCode = IngestionErrorCode.INVALID_IDENTIFIER_FORMAT):
        super().__init__(message)
        self.code = code


def normalize_identifier(raw: str | None, field_name: str = "identifier") -> str:
    """Normalize and validate a courier_code or AWB tracking string.

    Rules from Section 3.1:
    1. Strip leading and trailing whitespace (.strip()).
    2. Convert to uppercase ASCII (.upper()).
    3. Retain leading zeros and internal hyphens.
    4. Reject empty string, internal whitespace, or characters outside ^[A-Z0-9-]+$.
    """
    if raw is None:
        raise NormalizationError(f"{field_name} cannot be null or None")

    trimmed = raw.strip()
    if not trimmed:
        raise NormalizationError(f"{field_name} cannot be empty or whitespace-only")

    # Check for internal whitespace (spaces, tabs, newlines)
    if any(char.isspace() for char in trimmed):
        raise NormalizationError(f"{field_name} '{raw}' contains forbidden internal whitespace")

    uppercased = trimmed.upper()
    if not IDENTIFIER_PATTERN.match(uppercased):
        raise NormalizationError(
            f"{field_name} '{raw}' contains unsupported characters; must match ^[A-Z0-9-]+$"
        )

    return uppercased


def normalize_matching_key(courier_code: str | None, awb: str | None) -> tuple[str, str]:
    """Return normalized composite matching tuple: (normalized_courier_code, normalized_awb)."""
    norm_courier = normalize_identifier(courier_code, field_name="courier_code")
    norm_awb = normalize_identifier(awb, field_name="awb")
    return (norm_courier, norm_awb)
