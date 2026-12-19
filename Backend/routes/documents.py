"""
Secure document upload, listing, inspection, and OCR re-run routes.

Duplicate uploads are ACCEPTED (never silently dropped or blocked) using
UUID stored filenames, flagged with is_duplicate=True and duplicate_of_document_id,
and surfaced for human review.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import (
    Claim,
    Document,
    DocumentType,
    ExtractedField,
    OcrResult,
    User,
    VerificationResult,
    utc_now,
)
from schemas import DocumentSummaryResponse, VerificationResultResponse
from services.firebase_auth import (
    STAFF_ROLES,
    ensure_claim_access,
    get_current_user,
    require_verification_role,
)
from services.ocr import extract_text_from_document, save_ocr_result_atomic
from services.verification import analyze_document_and_extract_fields, run_claim_verification
from utils.file_handler import get_upload_dir, resolve_stored_file_path, save_validated_upload
from utils.helpers import (
    compute_claim_completeness,
    get_accessible_claim_ids,
    get_claim_by_identifier,
)

router = APIRouter(prefix="/api/documents", tags=["Documents"])


def _serialize_doc(
    db: Session,
    doc: Document,
    *,
    allowed_claim_ids: set[int] | None = None,
) -> DocumentSummaryResponse:
    latest_ocr = (
        db.query(OcrResult)
        .filter(OcrResult.document_id == doc.id, OcrResult.is_latest.is_(True))
        .first()
    )
    doc_type = doc.classified_document_type or doc.declared_document_type
    cls_conf = doc.analysis.classification_confidence if doc.analysis else None
    dup_ref_id = doc.duplicate_of_document_id
    # Never leak another claimant's document ID through duplicate_of_document_id
    if dup_ref_id is not None and allowed_claim_ids is not None:
        ref_claim_id = (
            db.query(Document.claim_id).filter(Document.id == dup_ref_id).scalar()
        )
        if ref_claim_id not in allowed_claim_ids:
            dup_ref_id = None
    return DocumentSummaryResponse(
        id=doc.id,
        claim_id=doc.claim_id,
        claim_number=doc.claim.claim_number if doc.claim else None,
        original_filename=doc.original_filename,
        file_extension=doc.file_extension,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        sha256_hash=doc.sha256_hash,
        declared_document_type_id=doc.declared_document_type_id,
        classified_document_type_id=doc.classified_document_type_id,
        document_type_name=doc_type.name if doc_type else "Unknown",
        ocr_status=doc.ocr_status,
        ocr_confidence=latest_ocr.ocr_confidence if latest_ocr else None,
        classification_confidence=cls_conf,
        is_duplicate=doc.is_duplicate,
        duplicate_of_document_id=dup_ref_id,
        is_suspicious=doc.is_suspicious,
        uploaded_at=doc.uploaded_at,
    )


@router.get("", response_model=list[DocumentSummaryResponse])
def list_documents(
    claim_id: str | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSummaryResponse]:
    query = db.query(Document).options(
        joinedload(Document.claim),
        joinedload(Document.declared_document_type),
        joinedload(Document.classified_document_type),
        joinedload(Document.analysis),
    )

    if claim_id and claim_id.strip():
        claim = get_claim_by_identifier(db, claim_id.strip())
        ensure_claim_access(db, current_user, claim)
        query = query.filter(Document.claim_id == claim.id)

    allowed_claim_ids_set: set[int] | None = None
    if current_user.role_code not in STAFF_ROLES:
        allowed_claim_ids = get_accessible_claim_ids(db, current_user)
        if not allowed_claim_ids:
            return []
        allowed_claim_ids_set = set(allowed_claim_ids)
        query = query.filter(Document.claim_id.in_(allowed_claim_ids))

    docs = query.order_by(Document.uploaded_at.desc()).all()
    results = [_serialize_doc(db, d, allowed_claim_ids=allowed_claim_ids_set) for d in docs]
    if doc_type and doc_type.strip().lower() not in ("all", "all document types"):
        target = doc_type.strip().lower()
        results = [r for r in results if (r.document_type_name or "").lower() == target]
    return results


@router.post("/upload", status_code=status.HTTP_201_CREATED)
def upload_document(
    claim_id: str = Form(...),
    file: UploadFile = File(...),
    document_type_id: int | None = Form(default=None),
    document_type_code: str | None = Form(default=None),
    run_ocr: bool = Form(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    claim = get_claim_by_identifier(db, claim_id)
    ensure_claim_access(db, current_user, claim)

    declared_type: DocumentType | None = None
    if document_type_id is not None:
        declared_type = db.query(DocumentType).filter(DocumentType.id == document_type_id).first()
    elif document_type_code and document_type_code.strip():
        declared_type = (
            db.query(DocumentType)
            .filter(DocumentType.code == document_type_code.strip().upper())
            .first()
        )

    saved = save_validated_upload(file)

    # Check exact SHA-256 duplicate (accept & flag!).
    # For CLAIMANT uploads, scope duplicate check strictly to their own accessible
    # claims so they cannot probe file hashes or leak document IDs from other users.
    allowed_claim_ids_set: set[int] | None = None
    dup_query = db.query(Document).filter(Document.sha256_hash == saved.sha256_hash)
    if current_user.role_code not in STAFF_ROLES:
        allowed_claim_ids = get_accessible_claim_ids(db, current_user)
        allowed_claim_ids_set = set(allowed_claim_ids)
        dup_query = dup_query.filter(Document.claim_id.in_(allowed_claim_ids))
    existing_dup = dup_query.order_by(Document.uploaded_at.asc()).first()

    now = utc_now()
    doc = Document(
        claim_id=claim.id,
        uploaded_by_user_id=current_user.id,
        declared_document_type_id=declared_type.id if declared_type else None,
        original_filename=saved.original_filename,
        stored_filename=saved.stored_filename,
        file_path=saved.file_path,
        file_extension=saved.file_extension,
        mime_type=saved.mime_type,
        file_size_bytes=saved.file_size_bytes,
        sha256_hash=saved.sha256_hash,
        is_duplicate=existing_dup is not None,
        duplicate_of_document_id=existing_dup.id if existing_dup else None,
        is_suspicious=existing_dup is not None,
        ocr_status="PENDING",
        uploaded_at=now,
        updated_at=now,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    latest_ocr: OcrResult | None = None
    if run_ocr:
        ocr_out = extract_text_from_document(doc.file_path, doc.file_extension)
        latest_ocr = save_ocr_result_atomic(db, doc.id, ocr_out)

    analysis, extracted_dict = analyze_document_and_extract_fields(db, doc, latest_ocr)
    completeness = compute_claim_completeness(db, claim)
    db.commit()
    db.refresh(doc)

    # Generate decision-support verification comparisons immediately so the
    # upload response & UI show expected vs extracted match/mismatch results.
    # Never auto-approves or rejects any claim.
    verification_summary = run_claim_verification(
        db,
        claim,
        triggered_by_user_id=current_user.id,
        triggered_by_role=current_user.role_code,
    )
    db.refresh(doc)
    is_staff = current_user.role_code in STAFF_ROLES
    base_response: dict[str, Any] = {
        "document": _serialize_doc(
            db,
            doc,
            allowed_claim_ids=None if is_staff else set(get_accessible_claim_ids(db, current_user)),
        ).model_dump(),
        "upload_status": "UPLOADED",
        "ocr_status": doc.ocr_status,
        "ocr_confidence": float(latest_ocr.ocr_confidence) if (latest_ocr and latest_ocr.ocr_confidence is not None) else None,
        "ocr_error": latest_ocr.error_message if latest_ocr else None,
        "classification_confidence": float(analysis.classification_confidence) if analysis.classification_confidence is not None else None,
        "is_duplicate": doc.is_duplicate,
        "is_suspicious": doc.is_suspicious,
        "suspicious_flags": analysis.suspicious_flags or [],
        "missing_required_fields": analysis.missing_required_fields or [],
        "completeness_score": completeness["score"],
        "verification_summary": {
            "checks_count": verification_summary["checks_count"],
            "has_suspicious_flags": verification_summary["has_suspicious_flags"],
            "completeness": verification_summary["completeness"],
            "note": verification_summary["note"],
        },
    }
    if not is_staff:
        # Claimants receive processing status & permitted confidence scores only,
        # never staff-only OCR inspection text or internal extraction history.
        return base_response

    detail_payload = _build_document_detail_payload(db, doc, current_user)
    return {
        **detail_payload,
        **base_response,
        "extracted_fields_map": extracted_dict,
    }


def _build_document_detail_payload(
    db: Session,
    doc: Document,
    current_user: User,
) -> dict[str, Any]:
    ocr_history = (
        db.query(OcrResult)
        .filter(OcrResult.document_id == doc.id)
        .order_by(OcrResult.processed_at.desc(), OcrResult.id.desc())
        .all()
    )
    latest_ocr = next((o for o in ocr_history if o.is_latest), None)
    fields = (
        db.query(ExtractedField)
        .filter(ExtractedField.ocr_result_id == latest_ocr.id)
        .all()
        if latest_ocr
        else []
    )
    vr_rows = (
        db.query(VerificationResult)
        .filter(
            VerificationResult.claim_id == doc.claim_id,
            (VerificationResult.document_id == doc.id)
            | (VerificationResult.document_id.is_(None)),
        )
        .order_by(VerificationResult.checked_at.desc(), VerificationResult.id.asc())
        .all()
    )
    allowed_claim_ids_set = (
        None
        if current_user.role_code in STAFF_ROLES
        else set(get_accessible_claim_ids(db, current_user))
    )
    return {
        "document": _serialize_doc(db, doc, allowed_claim_ids=allowed_claim_ids_set).model_dump(),
        "latest_ocr": (
            {
                "id": latest_ocr.id,
                "engine_name": latest_ocr.engine_name,
                "ocr_status": latest_ocr.ocr_status,
                "ocr_confidence": float(latest_ocr.ocr_confidence) if latest_ocr.ocr_confidence is not None else None,
                "page_count": latest_ocr.page_count,
                "raw_text": latest_ocr.raw_text,
                "cleaned_text": latest_ocr.cleaned_text,
                "error_message": latest_ocr.error_message,
                "processed_at": latest_ocr.processed_at,
            }
            if latest_ocr
            else None
        ),
        "ocr_runs_count": len(ocr_history),
        "ocr_history": [
            {
                "id": o.id,
                "engine_name": o.engine_name,
                "ocr_status": o.ocr_status,
                "ocr_confidence": float(o.ocr_confidence) if o.ocr_confidence is not None else None,
                "page_count": o.page_count,
                "is_latest": o.is_latest,
                "error_message": o.error_message,
                "processed_at": o.processed_at,
            }
            for o in ocr_history
        ],
        "extracted_fields": [
            {
                "field_name": f.field_name,
                "field_value": f.field_value,
                "normalized_value": f.normalized_value,
                "is_missing": f.is_missing,
                "is_unreadable": f.is_unreadable,
            }
            for f in fields
        ],
        "verification_results": [
            VerificationResultResponse.model_validate(v).model_dump() for v in vr_rows
        ],
        "analysis": (
            {
                "analysis_status": doc.analysis.analysis_status,
                "classification_method": doc.analysis.classification_method,
                "classification_confidence": float(doc.analysis.classification_confidence) if doc.analysis.classification_confidence is not None else None,
                "ocr_confidence": float(doc.analysis.ocr_confidence) if doc.analysis.ocr_confidence is not None else None,
                "similarity_score": float(doc.analysis.similarity_score) if doc.analysis.similarity_score is not None else None,
                "is_exact_duplicate": doc.analysis.is_exact_duplicate,
                "is_near_duplicate": doc.analysis.is_near_duplicate,
                "matched_document_id": doc.analysis.matched_document_id,
                "is_suspicious": doc.analysis.is_suspicious,
                "suspicious_flags": doc.analysis.suspicious_flags or [],
                "missing_required_fields": doc.analysis.missing_required_fields or [],
                "summary": doc.analysis.summary,
            }
            if doc.analysis
            else None
        ),
    }


@router.get("/{document_id}")
def get_document_detail(
    document_id: int,
    current_user: User = Depends(require_verification_role),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """OCR text, extraction, and verification inspection endpoint (staff roles only)."""
    doc = (
        db.query(Document)
        .options(
            joinedload(Document.claim),
            joinedload(Document.declared_document_type),
            joinedload(Document.classified_document_type),
            joinedload(Document.analysis),
        )
        .filter(Document.id == document_id)
        .first()
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    ensure_claim_access(db, current_user, doc.claim)
    return _build_document_detail_payload(db, doc, current_user)


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Securely download an uploaded claim document after ownership/RBAC check."""
    doc = (
        db.query(Document)
        .options(joinedload(Document.claim))
        .filter(Document.id == document_id)
        .first()
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    ensure_claim_access(db, current_user, doc.claim)

    resolved = resolve_stored_file_path(doc.file_path)
    upload_root = get_upload_dir()
    if upload_root not in resolved.parents or not resolved.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored document file is unavailable.",
        )

    return FileResponse(
        path=str(resolved),
        media_type=doc.mime_type or "application/octet-stream",
        filename=doc.original_filename,
    )


@router.post("/{document_id}/ocr")
def rerun_document_ocr(
    document_id: int,
    _staff: User = Depends(require_verification_role),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    doc = db.query(Document).filter(Document.id == document_id).first()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    ocr_out = extract_text_from_document(doc.file_path, doc.file_extension)
    new_ocr = save_ocr_result_atomic(db, doc.id, ocr_out)
    analysis, extracted = analyze_document_and_extract_fields(db, doc, new_ocr)
    db.commit()

    return {
        "document_id": doc.id,
        "ocr_result_id": new_ocr.id,
        "ocr_status": new_ocr.ocr_status,
        "ocr_confidence": float(new_ocr.ocr_confidence) if new_ocr.ocr_confidence is not None else None,
        "classification_confidence": float(analysis.classification_confidence) if analysis.classification_confidence is not None else None,
        "error_message": new_ocr.error_message,
        "extracted_fields": extracted,
    }
