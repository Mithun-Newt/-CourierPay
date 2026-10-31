from datetime import datetime
from pydantic import BaseModel, ConfigDict


class QuarantinedRowResponse(BaseModel):
    row_index: int
    remittance_line_id: str | None = None
    matching_key: str | None = None
    error_code: str
    failure_reason: str
    raw_payload: dict

    model_config = ConfigDict(from_attributes=True)


class ImportBatchResponse(BaseModel):
    batch_id: str
    file_hash: str
    import_type: str
    filename: str
    status: str
    total_rows: int
    accepted_rows: int
    quarantined_rows: int
    rejected_rows: int
    summary: dict | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ImportBatchDetailResponse(ImportBatchResponse):
    quarantined_sample: list[QuarantinedRowResponse] = []
