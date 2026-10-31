from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import ImportBatch, QuarantinedRow
from app.schemas.imports import ImportBatchDetailResponse, ImportBatchResponse, QuarantinedRowResponse
from app.services.import_service import (
    DuplicateFileError,
    MalformedHeaderError,
    import_orders_csv,
    import_remittances_csv,
)

router = APIRouter(prefix="/imports", tags=["Imports"])


@router.post(
    "/orders",
    response_model=ImportBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import orders CSV file",
)
async def import_orders(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ImportBatchResponse:
    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    try:
        batch = import_orders_csv(db=db, filename=file.filename or "orders.csv", content=content)
        return ImportBatchResponse(
            batch_id=batch.id,
            file_hash=batch.file_hash,
            import_type=batch.import_type,
            filename=batch.filename,
            status=batch.status,
            total_rows=batch.total_rows,
            accepted_rows=batch.accepted_rows,
            quarantined_rows=batch.quarantined_rows,
            rejected_rows=batch.rejected_rows,
            summary=batch.summary,
            created_at=batch.created_at,
        )
    except DuplicateFileError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"File with hash {e.file_hash} already imported in batch {e.batch_id}",
        )
    except MalformedHeaderError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.detail,
        )


@router.post(
    "/remittances",
    response_model=ImportBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import remittances CSV file",
)
async def import_remittances(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ImportBatchResponse:
    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    try:
        batch = import_remittances_csv(db=db, filename=file.filename or "remittances.csv", content=content)
        return ImportBatchResponse(
            batch_id=batch.id,
            file_hash=batch.file_hash,
            import_type=batch.import_type,
            filename=batch.filename,
            status=batch.status,
            total_rows=batch.total_rows,
            accepted_rows=batch.accepted_rows,
            quarantined_rows=batch.quarantined_rows,
            rejected_rows=batch.rejected_rows,
            summary=batch.summary,
            created_at=batch.created_at,
        )
    except DuplicateFileError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"File with hash {e.file_hash} already imported in batch {e.batch_id}",
        )
    except MalformedHeaderError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.detail,
        )


@router.get(
    "/{batch_id}",
    response_model=ImportBatchDetailResponse,
    summary="Get import batch status and quarantine sample",
)
def get_import_batch(
    batch_id: str,
    db: Session = Depends(get_db),
) -> ImportBatchDetailResponse:
    batch = db.query(ImportBatch).filter(ImportBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Import batch {batch_id} not found",
        )

    quarantined = (
        db.query(QuarantinedRow)
        .filter(QuarantinedRow.import_batch_id == batch_id)
        .order_by(QuarantinedRow.row_index.asc())
        .limit(50)
        .all()
    )

    q_sample = [
        QuarantinedRowResponse(
            row_index=q.row_index,
            remittance_line_id=q.remittance_line_id,
            matching_key=q.matching_key,
            error_code=q.error_code,
            failure_reason=q.failure_reason,
            raw_payload=q.raw_payload,
        )
        for q in quarantined
    ]

    return ImportBatchDetailResponse(
        batch_id=batch.id,
        file_hash=batch.file_hash,
        import_type=batch.import_type,
        filename=batch.filename,
        status=batch.status,
        total_rows=batch.total_rows,
        accepted_rows=batch.accepted_rows,
        quarantined_rows=batch.quarantined_rows,
        rejected_rows=batch.rejected_rows,
        summary=batch.summary,
        created_at=batch.created_at,
        quarantined_sample=q_sample,
    )
