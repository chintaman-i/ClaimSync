"""
AI-assisted document analysis & verification engine for ClaimSync.

IMPORTANT:
- This service provides DECISION-SUPPORT ONLY.
- It NEVER sets a claim status to APPROVED, REJECTED, or SETTLED.
- OCR output alone is NEVER proof of document authenticity.
- Four confidence/score metrics are kept strictly separate:
    1. ocr_confidence            - how clearly Tesseract read text
    2. classification_confidence - rule/keyword classifier confidence
    3. similarity_score          - RapidFuzz text matching score
    4. verification_confidence   - heuristic confidence for a specific check
"""

from __future__ import annotations

import os
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from models import (
    Claim,
    ClaimStatusHistory,
    ClaimTypeDocumentRequirement,
    Document,
    DocumentAnalysis,
    DocumentType,
    ExtractedField,
    Nominee,
    OcrResult,
    Policy,
    Policyholder,
    VerificationResult,
    utc_now,
)
from services.classification import classify_document
from services.extraction import extract_fields_from_text, normalize_date_str, to_field_dict
from utils.helpers import compute_claim_completeness


def _to_dec(val: float | Decimal | None) -> Decimal | None:
    if val is None:
        return None
    clamped = max(0.0, min(100.0, float(val)))
    return Decimal(f"{clamped:.2f}")


def _name_similarity(expected: str | None, actual: str | None) -> float | None:
    if not expected or not actual:
        return None
    return float(fuzz.token_set_ratio(expected.strip().lower(), actual.strip().lower()))


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    norm = normalize_date_str(value) or value
    try:
        return datetime.strptime(norm, "%Y-%m-%d").date()
    except ValueError:
        return None


def analyze_document_and_extract_fields(
    db: Session,
    doc: Document,
    ocr_result: OcrResult | None,
) -> tuple[DocumentAnalysis, dict[str, Any]]:
    """
    Classify a document, extract fields from its latest OCR result, detect
    same-claim near-duplicates and suspicious indicators, and persist
    `extracted_fields` + `document_analysis`.
    """
    text = ocr_result.cleaned_text if ocr_result else ""
    ocr_conf = ocr_result.ocr_confidence if ocr_result else None
    ocr_unreadable = ocr_result is None or ocr_result.ocr_status in ("FAILED", "UNREADABLE")

    cls_result = classify_document(text, doc.original_filename)
    predicted_type: DocumentType | None = None
    if cls_result.document_type_code:
        predicted_type = (
            db.query(DocumentType)
            .filter(DocumentType.code == cls_result.document_type_code)
            .first()
        )
    if predicted_type is not None:
        doc.classified_document_type_id = predicted_type.id

    # Determine expected fields from classified type (or declared type fallback)
    effective_type = predicted_type
    if effective_type is None and doc.declared_document_type_id is not None:
        effective_type = (
            db.query(DocumentType).filter(DocumentType.id == doc.declared_document_type_id).first()
        )
    expected_fields = (
        list(effective_type.expected_fields)
        if effective_type and isinstance(effective_type.expected_fields, list)
        else []
    )

    extracted_items, missing_fields = extract_fields_from_text(
        text,
        expected_fields,
        ocr_unreadable=ocr_unreadable,
    )

    # Replace extracted_fields for this specific OCR run (idempotent per ocr_result_id)
    if ocr_result is not None:
        db.query(ExtractedField).filter(ExtractedField.ocr_result_id == ocr_result.id).delete()
        db.flush()
        for item in extracted_items:
            db.add(
                ExtractedField(
                    document_id=doc.id,
                    ocr_result_id=ocr_result.id,
                    field_name=item.field_name,
                    field_value=item.field_value,
                    normalized_value=item.normalized_value,
                    extraction_method=item.extraction_method,
                    ocr_confidence=ocr_conf,
                    is_missing=item.is_missing,
                    is_unreadable=item.is_unreadable,
                    extracted_at=utc_now(),
                )
            )

    # Same-claim duplicate & near-duplicate checks (composite FK enforces same claim_id)
    dup_threshold = float(os.getenv("DUPLICATE_TEXT_SIMILARITY_THRESHOLD", "90"))
    is_exact_same_claim_dup = False
    is_near_dup = False
    best_dup_score: float | None = None
    matched_same_claim_doc_id: int | None = None

    sibling_docs = (
        db.query(Document).filter(Document.claim_id == doc.claim_id, Document.id != doc.id).all()
    )
    for sib in sibling_docs:
        if sib.sha256_hash == doc.sha256_hash:
            is_exact_same_claim_dup = True
            matched_same_claim_doc_id = sib.id
            best_dup_score = 100.0
            break
        if text and len(text) >= 40:
            sib_ocr = (
                db.query(OcrResult)
                .filter(OcrResult.document_id == sib.id, OcrResult.is_latest.is_(True))
                .first()
            )
            if sib_ocr and sib_ocr.cleaned_text and len(sib_ocr.cleaned_text) >= 40:
                sim = float(fuzz.token_set_ratio(text.lower(), sib_ocr.cleaned_text.lower()))
                if best_dup_score is None or sim > best_dup_score:
                    best_dup_score = sim
                    if sim >= dup_threshold:
                        is_near_dup = True
                        matched_same_claim_doc_id = sib.id

    suspicious_flags: list[str] = []
    if doc.is_duplicate:
        suspicious_flags.append("EXACT_DUPLICATE_HASH")
    if is_near_dup:
        suspicious_flags.append("NEAR_DUPLICATE_TEXT")
    if ocr_result is not None and ocr_result.ocr_status == "UNREADABLE":
        suspicious_flags.append("OCR_UNREADABLE")
    low_ocr_thresh = float(os.getenv("OCR_LOW_CONFIDENCE_THRESHOLD", "60"))
    if ocr_conf is not None and float(ocr_conf) < low_ocr_thresh:
        suspicious_flags.append("LOW_OCR_CONFIDENCE")
    if (
        doc.declared_document_type_id is not None
        and predicted_type is not None
        and doc.declared_document_type_id != predicted_type.id
        and float(cls_result.classification_confidence) >= 60.0
    ):
        suspicious_flags.append("DECLARED_VS_CLASSIFIED_TYPE_MISMATCH")

    is_suspicious = len(suspicious_flags) > 0
    if is_suspicious:
        doc.is_suspicious = True

    analysis_status = "NEEDS_REVIEW" if (is_suspicious or missing_fields or ocr_unreadable) else "COMPLETED"
    summary_parts: list[str] = []
    if predicted_type:
        summary_parts.append(
            f"Classified as {predicted_type.name} ({cls_result.classification_confidence}% rule confidence)."
        )
    else:
        summary_parts.append("Document type could not be determined automatically.")
    if missing_fields:
        summary_parts.append(f"Missing fields: {', '.join(missing_fields)}.")
    if suspicious_flags:
        summary_parts.append(f"Flags for human review: {', '.join(suspicious_flags)}.")

    existing_analysis = (
        db.query(DocumentAnalysis).filter(DocumentAnalysis.document_id == doc.id).first()
    )
    now = utc_now()
    if existing_analysis is None:
        analysis = DocumentAnalysis(
            document_id=doc.id,
            claim_id=doc.claim_id,
            predicted_document_type_id=predicted_type.id if predicted_type else None,
            classification_method=cls_result.method,
            classification_confidence=cls_result.classification_confidence,
            ocr_confidence=ocr_conf,
            similarity_score=_to_dec(best_dup_score),
            is_exact_duplicate=is_exact_same_claim_dup or doc.is_duplicate,
            is_near_duplicate=is_near_dup,
            matched_document_id=matched_same_claim_doc_id,
            is_suspicious=is_suspicious,
            suspicious_flags=suspicious_flags,
            missing_required_fields=missing_fields,
            analysis_status=analysis_status,
            summary=" ".join(summary_parts),
            analyzed_at=now,
        )
        db.add(analysis)
    else:
        analysis = existing_analysis
        analysis.predicted_document_type_id = predicted_type.id if predicted_type else None
        analysis.classification_method = cls_result.method
        analysis.classification_confidence = cls_result.classification_confidence
        analysis.ocr_confidence = ocr_conf
        analysis.similarity_score = _to_dec(best_dup_score)
        analysis.is_exact_duplicate = is_exact_same_claim_dup or doc.is_duplicate
        analysis.is_near_duplicate = is_near_dup
        analysis.matched_document_id = matched_same_claim_doc_id
        analysis.is_suspicious = is_suspicious
        analysis.suspicious_flags = suspicious_flags
        analysis.missing_required_fields = missing_fields
        analysis.analysis_status = analysis_status
        analysis.summary = " ".join(summary_parts)
        analysis.analyzed_at = now

    return analysis, to_field_dict(extracted_items)


def _compute_verification_confidence(
    ocr_conf: Decimal | None,
    cls_conf: Decimal | None,
    similarity: float | None,
) -> Decimal | None:
    """Weighted decision-support indicator kept strictly separate from raw scores."""
    parts: list[tuple[float, float]] = []
    if ocr_conf is not None:
        parts.append((float(ocr_conf), 0.30))
    if cls_conf is not None:
        parts.append((float(cls_conf), 0.20))
    if similarity is not None:
        parts.append((float(similarity), 0.50))
    if not parts:
        return None
    total_w = sum(w for _, w in parts)
    score = sum(val * w for val, w in parts) / total_w
    return _to_dec(score)


def run_claim_verification(
    db: Session,
    claim: Claim,
    *,
    triggered_by_user_id: int | None = None,
    triggered_by_role: str | None = None,
) -> dict[str, Any]:
    """
    Execute all rule-based verification checks for a claim (decision-support only).

    Replaces previous VerificationResult rows for the claim and logs an AI-note
    entry in claim_status_history without changing claim status to a final decision.
    """
    name_threshold = float(os.getenv("NAME_MATCH_THRESHOLD", "80"))
    policy = db.query(Policy).filter(Policy.id == claim.policy_id).first()
    policyholder = db.query(Policyholder).filter(Policyholder.id == claim.policyholder_id).first()
    nominee = (
        db.query(Nominee).filter(Nominee.id == claim.nominee_id).first()
        if claim.nominee_id is not None
        else None
    )

    docs = db.query(Document).filter(Document.claim_id == claim.id).all()

    # Clear prior automated checks for clean re-run
    db.query(VerificationResult).filter(VerificationResult.claim_id == claim.id).delete()
    db.flush()

    now = utc_now()
    checks: list[VerificationResult] = []
    any_suspicious = False

    def add_check(
        *,
        document_id: int | None,
        category: str,
        name: str,
        expected: str | None,
        extracted: str | None,
        ocr_conf: Decimal | None = None,
        cls_conf: Decimal | None = None,
        similarity: float | None = None,
        status_val: str,
        severity: str,
        explanation: str,
    ) -> None:
        nonlocal any_suspicious
        if status_val in ("SUSPICIOUS", "DUPLICATE", "MISMATCH"):
            any_suspicious = True
        checks.append(
            VerificationResult(
                claim_id=claim.id,
                document_id=document_id,
                check_category=category,
                check_name=name,
                expected_value=expected,
                extracted_value=extracted,
                ocr_confidence=ocr_conf,
                classification_confidence=cls_conf,
                similarity_score=_to_dec(similarity),
                verification_confidence=_compute_verification_confidence(
                    ocr_conf, cls_conf, similarity
                ),
                verification_status=status_val,
                severity=severity,
                explanation=explanation,
                is_human_reviewed=False,
                checked_at=now,
            )
        )

    # 1. Policy status & claim amount sanity check
    if policy is not None:
        add_check(
            document_id=None,
            category="policy_check",
            name="Policy Status",
            expected="ACTIVE",
            extracted=policy.status,
            similarity=100.0 if policy.status == "ACTIVE" else 0.0,
            status_val="MATCH" if policy.status == "ACTIVE" else "NEEDS_REVIEW",
            severity="INFO" if policy.status == "ACTIVE" else "WARNING",
            explanation=(
                "Policy is ACTIVE."
                if policy.status == "ACTIVE"
                else f"Policy status is {policy.status}; human reviewer must verify eligibility."
            ),
        )
        amt_ok = claim.claim_amount <= policy.sum_assured
        add_check(
            document_id=None,
            category="policy_check",
            name="Claim Amount vs Sum Assured",
            expected=f"<= {policy.sum_assured}",
            extracted=str(claim.claim_amount),
            status_val="MATCH" if amt_ok else "MISMATCH",
            severity="INFO" if amt_ok else "CRITICAL",
            explanation=(
                "Requested claim amount is within policy sum assured."
                if amt_ok
                else "Requested claim amount exceeds policy sum assured."
            ),
        )

    # 2. Incident date checks
    if claim.incident_date is not None:
        if claim.incident_date > date.today():
            add_check(
                document_id=None,
                category="date_check",
                name="Incident Date Not In Future",
                expected=f"<= {date.today().isoformat()}",
                extracted=claim.incident_date.isoformat(),
                status_val="SUSPICIOUS",
                severity="CRITICAL",
                explanation="Incident/death date is in the future.",
            )
        elif policy is not None and claim.incident_date < policy.start_date:
            add_check(
                document_id=None,
                category="date_check",
                name="Incident Date vs Policy Start Date",
                expected=f">= {policy.start_date.isoformat()}",
                extracted=claim.incident_date.isoformat(),
                status_val="MISMATCH",
                severity="CRITICAL",
                explanation="Incident date is earlier than the policy start date.",
            )

    # 3. Document-level analysis, OCR readability, duplicates & field comparisons
    for doc in docs:
        latest_ocr = (
            db.query(OcrResult)
            .filter(OcrResult.document_id == doc.id, OcrResult.is_latest.is_(True))
            .first()
        )
        analysis, extracted = analyze_document_and_extract_fields(db, doc, latest_ocr)
        ocr_conf = latest_ocr.ocr_confidence if latest_ocr else None
        cls_conf = analysis.classification_confidence

        if doc.is_duplicate or analysis.is_near_duplicate:
            add_check(
                document_id=doc.id,
                category="duplicate_check",
                name=f"Duplicate Check ({doc.original_filename})",
                expected="Unique document",
                extracted="Exact duplicate" if doc.is_duplicate else "Near duplicate",
                ocr_conf=ocr_conf,
                cls_conf=cls_conf,
                similarity=float(analysis.similarity_score) if analysis.similarity_score else 100.0,
                status_val="DUPLICATE",
                severity="WARNING",
                explanation="Document flagged as exact or near duplicate. Accepted for human review.",
            )

        if latest_ocr is None or latest_ocr.ocr_status in ("FAILED", "UNREADABLE"):
            reason = (
                latest_ocr.error_message
                if latest_ocr and latest_ocr.error_message
                else "OCR text could not be extracted reliably."
            )
            add_check(
                document_id=doc.id,
                category="ocr_readability",
                name=f"OCR Readability ({doc.original_filename})",
                expected="Readable text",
                extracted=latest_ocr.ocr_status if latest_ocr else "MISSING_OCR",
                ocr_conf=ocr_conf,
                cls_conf=cls_conf,
                status_val="UNREADABLE",
                severity="WARNING",
                explanation=reason,
            )

        if analysis.suspicious_flags:
            non_dup_flags = [
                f for f in analysis.suspicious_flags if f not in ("EXACT_DUPLICATE_HASH", "NEAR_DUPLICATE_TEXT")
            ]
            if non_dup_flags:
                add_check(
                    document_id=doc.id,
                    category="suspicious_flag",
                    name=f"Document Review Flags ({doc.original_filename})",
                    expected="No warning flags",
                    extracted=", ".join(non_dup_flags),
                    ocr_conf=ocr_conf,
                    cls_conf=cls_conf,
                    status_val="SUSPICIOUS",
                    severity="WARNING",
                    explanation="Heuristic indicators require manual reviewer verification.",
                )

        if analysis.missing_required_fields:
            add_check(
                document_id=doc.id,
                category="missing_field",
                name=f"Missing Fields ({doc.original_filename})",
                expected="All expected fields extracted",
                extracted=", ".join(analysis.missing_required_fields),
                ocr_conf=ocr_conf,
                cls_conf=cls_conf,
                status_val="MISSING",
                severity="WARNING",
                explanation="Some expected document fields were not found in OCR output.",
            )

        # Policy number comparison
        if policy is not None and extracted.get("policy_number"):
            extracted_pol = extracted["policy_number"]
            expected_pol = policy.policy_number.upper().replace(" ", "")
            sim = float(fuzz.ratio(expected_pol, extracted_pol))
            status_val = "MATCH" if extracted_pol == expected_pol else ("PARTIAL_MATCH" if sim >= 85 else "MISMATCH")
            add_check(
                document_id=doc.id,
                category="field_comparison",
                name="Policy Number Match",
                expected=policy.policy_number,
                extracted=extracted_pol,
                ocr_conf=ocr_conf,
                cls_conf=cls_conf,
                similarity=sim,
                status_val=status_val,
                severity="INFO" if status_val == "MATCH" else "CRITICAL",
                explanation="Compares extracted policy number against stored policy record.",
            )

        # Policyholder / deceased name comparison
        extracted_person = extracted.get("deceased_name") or extracted.get("policyholder_name")
        if policyholder is not None and extracted_person:
            sim = _name_similarity(policyholder.full_name, extracted_person)
            if sim is not None:
                status_val = (
                    "MATCH" if sim >= name_threshold else ("PARTIAL_MATCH" if sim >= 60 else "MISMATCH")
                )
                add_check(
                    document_id=doc.id,
                    category="field_comparison",
                    name="Policyholder / Deceased Name Match",
                    expected=policyholder.full_name,
                    extracted=extracted_person,
                    ocr_conf=ocr_conf,
                    cls_conf=cls_conf,
                    similarity=sim,
                    status_val=status_val,
                    severity="INFO" if status_val == "MATCH" else "WARNING",
                    explanation="Fuzzy name comparison (RapidFuzz token_set_ratio).",
                )

        # Nominee name comparison
        if nominee is not None and (extracted.get("nominee_name") or extracted.get("claimant_name")):
            ext_nom = extracted.get("nominee_name") or extracted.get("claimant_name")
            sim = _name_similarity(nominee.full_name, ext_nom)
            if sim is not None:
                status_val = (
                    "MATCH" if sim >= name_threshold else ("PARTIAL_MATCH" if sim >= 60 else "MISMATCH")
                )
                add_check(
                    document_id=doc.id,
                    category="field_comparison",
                    name="Nominee / Claimant Name Match",
                    expected=nominee.full_name,
                    extracted=ext_nom,
                    ocr_conf=ocr_conf,
                    cls_conf=cls_conf,
                    similarity=sim,
                    status_val=status_val,
                    severity="INFO" if status_val == "MATCH" else "WARNING",
                    explanation="Compares extracted nominee/claimant name against policy nominee.",
                )

        # Extracted date of death vs claim incident date
        if extracted.get("date_of_death"):
            dod = _parse_iso_date(extracted["date_of_death"])
            if dod is not None and claim.incident_date is not None:
                matched = dod == claim.incident_date
                add_check(
                    document_id=doc.id,
                    category="date_check",
                    name="Date of Death vs Claim Incident Date",
                    expected=claim.incident_date.isoformat(),
                    extracted=dod.isoformat(),
                    ocr_conf=ocr_conf,
                    cls_conf=cls_conf,
                    similarity=100.0 if matched else 0.0,
                    status_val="MATCH" if matched else "MISMATCH",
                    severity="INFO" if matched else "CRITICAL",
                    explanation="Verifies date on death certificate matches registered claim incident date.",
                )

    # 4. Missing mandatory documents check
    completeness = compute_claim_completeness(db, claim)
    for item in completeness["checklist"]:
        if item["mandatory"] and item["status"] == "Missing":
            add_check(
                document_id=None,
                category="missing_document",
                name=f"Mandatory Document: {item['name']}",
                expected="Uploaded",
                extracted="Missing",
                status_val="MISSING",
                severity="WARNING",
                explanation=f"{item['name']} is required for this claim type and has not been uploaded yet.",
            )

    for c in checks:
        db.add(c)

    claim.has_suspicious_flags = any_suspicious
    claim.updated_at = now

    # Add AI-assisted note (never changes status to APPROVED/REJECTED/SETTLED!)
    db.add(
        ClaimStatusHistory(
            claim_id=claim.id,
            changed_by_user_id=triggered_by_user_id,
            previous_status=claim.status,
            new_status=claim.status,
            action="AI-assisted verification executed",
            actor_role=triggered_by_role or "SYSTEM",
            remarks=(
                f"Generated {len(checks)} decision-support check(s). "
                f"Completeness: {completeness['score']}%. "
                f"Suspicious/mismatch flags: {'Yes' if any_suspicious else 'No'}. "
                "Human review required for final claim decision."
            ),
            is_ai_note=True,
            created_at=now,
        )
    )

    db.commit()
    return {
        "claim_id": claim.id,
        "claim_number": claim.claim_number,
        "checks_count": len(checks),
        "completeness": completeness,
        "has_suspicious_flags": any_suspicious,
        "note": "AI verification is decision-support only. Human reviewer makes the final decision.",
    }
