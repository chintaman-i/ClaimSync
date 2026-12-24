"""
Document classification service for ClaimSync.

Uses the trained Scikit-learn TF-IDF + LogisticRegression model saved at:
    Backend/ml_artifacts/doc_classifier.joblib

Supported 6 approved categories:
    ID_PROOF, POLICY_DOCUMENT, CLAIM_FORM, DEATH_CERTIFICATE,
    MEDICAL_RECORD, NOMINEE_DOCUMENT

If the ML artifact has not been trained yet, falls back transparently to
`rule_keyword` (never claiming keyword matching is machine learning).
`classification_confidence` is always kept separate from `ocr_confidence`,
`similarity_score`, and `verification_confidence`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = BACKEND_DIR / "ml_artifacts"
MODEL_PATH = ARTIFACTS_DIR / "doc_classifier.joblib"
REPORT_PATH = ARTIFACTS_DIR / "evaluation_report.json"

_cached_pipeline: Any = None
_cached_mtime: float | None = None

# Transparent rule-based fallback (used only when .joblib artifact is unavailable)
DOCUMENT_KEYWORD_RULES: dict[str, dict[str, float]] = {
    "DEATH_CERTIFICATE": {
        "death certificate": 5.0,
        "certificate of death": 5.0,
        "date of death": 4.0,
        "place of death": 3.0,
        "deceased": 3.0,
        "registration number": 2.0,
        "registrar": 2.0,
    },
    "POLICY_DOCUMENT": {
        "policy document": 5.0,
        "policy schedule": 5.0,
        "policy bond": 5.0,
        "sum assured": 4.0,
        "policy number": 3.0,
        "policyholder": 3.0,
        "maturity date": 3.0,
    },
    "ID_PROOF": {
        "aadhaar": 5.0,
        "unique identification": 5.0,
        "permanent account number": 5.0,
        "pan card": 4.0,
        "passport": 4.5,
        "driving licence": 4.5,
        "voter id": 4.5,
    },
    "CLAIM_FORM": {
        "claim form": 5.0,
        "death claim form": 6.0,
        "claimant": 3.5,
        "incident date": 3.0,
        "claim amount": 3.5,
        "declaration": 2.0,
    },
    "MEDICAL_RECORD": {
        "discharge summary": 5.0,
        "hospital": 3.5,
        "diagnosis": 4.5,
        "admission date": 4.0,
        "medical report": 5.0,
        "physician": 3.0,
        "patient name": 4.0,
    },
    "NOMINEE_DOCUMENT": {
        "nominee declaration": 5.0,
        "primary nominee": 4.0,
        "share percentage": 4.0,
        "cancelled cheque": 5.0,
        "ifsc": 5.0,
        "passbook": 4.5,
        "account number": 4.0,
    },
}


@dataclass(frozen=True)
class ClassificationResult:
    document_type_code: str | None
    classification_confidence: Decimal
    method: str  # "sklearn_tfidf_logreg" | "rule_keyword" | "filename_hint_only"
    matched_keywords: list[str]


def load_ml_model() -> Any | None:
    """Lazily load (and reload if updated) the Scikit-learn pipeline artifact."""
    global _cached_pipeline, _cached_mtime
    if not MODEL_PATH.is_file():
        return None
    mtime = MODEL_PATH.stat().st_mtime
    if _cached_pipeline is None or _cached_mtime != mtime:
        import joblib

        _cached_pipeline = joblib.load(MODEL_PATH)
        _cached_mtime = mtime
    return _cached_pipeline


def load_evaluation_report() -> dict[str, Any] | None:
    """Read the persisted Scikit-learn evaluation JSON report if present."""
    if not REPORT_PATH.is_file():
        return None
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def _classify_with_rules(cleaned: str, original_filename: str) -> ClassificationResult:
    if not cleaned:
        fname = original_filename.lower()
        for doc_code, kw_map in DOCUMENT_KEYWORD_RULES.items():
            for phrase in kw_map:
                if phrase.replace(" ", "_") in fname or phrase in fname:
                    return ClassificationResult(
                        document_type_code=doc_code,
                        classification_confidence=Decimal("25.00"),
                        method="filename_hint_only",
                        matched_keywords=[phrase],
                    )
        return ClassificationResult(None, Decimal("0.00"), "rule_keyword", [])

    best_code: str | None = None
    best_score = 0.0
    total_score = 0.0
    best_matches: list[str] = []

    for doc_code, kw_map in DOCUMENT_KEYWORD_RULES.items():
        score = 0.0
        matches: list[str] = []
        for phrase, weight in kw_map.items():
            if phrase in cleaned:
                score += weight
                matches.append(phrase)
        total_score += score
        if score > best_score:
            best_score = score
            best_code = doc_code
            best_matches = matches

    if best_code is None or best_score < 2.0:
        return ClassificationResult(None, Decimal("0.00"), "rule_keyword", [])

    strength_ratio = min(1.0, best_score / 10.0)
    dominance_ratio = best_score / total_score if total_score > 0 else 0.0
    confidence = max(10.0, min(98.0, round((0.55 * strength_ratio + 0.45 * dominance_ratio) * 100.0, 2)))
    return ClassificationResult(best_code, Decimal(str(confidence)), "rule_keyword", best_matches)


def classify_document(text: str | None, original_filename: str = "") -> ClassificationResult:
    """
    Classify a document using the trained Scikit-learn model (when available).
    Falls back to rule_keyword only when the model file is missing or text is empty.
    """
    cleaned = (text or "").strip().lower()
    if not cleaned:
        return _classify_with_rules(cleaned, original_filename)

    pipeline = load_ml_model()
    if pipeline is None:
        return _classify_with_rules(cleaned, original_filename)

    probs = pipeline.predict_proba([cleaned])[0]
    classes = list(pipeline.classes_)
    best_idx = int(probs.argmax())
    best_code = str(classes[best_idx])
    best_prob = float(probs[best_idx])

    # Treat very low probability predictions as unknown so reviewers inspect manually
    if best_prob < 0.25:
        return ClassificationResult(
            document_type_code=None,
            classification_confidence=Decimal(f"{round(best_prob * 100.0, 2):.2f}"),
            method="sklearn_tfidf_logreg",
            matched_keywords=[],
        )

    matched = [
        phrase
        for phrase in DOCUMENT_KEYWORD_RULES.get(best_code, {})
        if phrase in cleaned
    ][:6]
    return ClassificationResult(
        document_type_code=best_code,
        classification_confidence=Decimal(f"{min(99.99, round(best_prob * 100.0, 2)):.2f}"),
        method="sklearn_tfidf_logreg",
        matched_keywords=matched,
    )
