"""
Repeatable Scikit-learn document classifier training & evaluation script for ClaimSync.

Model:
    TfidfVectorizer (unigrams + bigrams) + LogisticRegression (multiclass)

Six approved categories:
    1. ID_PROOF          (Identity Proof)
    2. POLICY_DOCUMENT   (Policy Document)
    3. CLAIM_FORM        (Claim Form)
    4. DEATH_CERTIFICATE (Death Certificate)
    5. MEDICAL_RECORD    (Medical Record)
    6. NOMINEE_DOCUMENT  (Nominee Document)

Transparency note:
    Trained on a curated SYNTHETIC labelled corpus created solely for this MCA
    academic project demonstration — NOT on real policyholder documents. All
    reported accuracy, precision, recall, F1-score, and confusion matrix values
    are computed directly from a held-out stratified test split.

Usage:
    cd D:\\ClaimSync\\ClaimSync\\Backend
    .\\venv\\Scripts\\python.exe -m scripts.train_classifier
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

BACKEND_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = BACKEND_DIR / "ml_artifacts"
MODEL_PATH = ARTIFACTS_DIR / "doc_classifier.joblib"
REPORT_PATH = ARTIFACTS_DIR / "evaluation_report.json"

LABELS = [
    "ID_PROOF",
    "POLICY_DOCUMENT",
    "CLAIM_FORM",
    "DEATH_CERTIFICATE",
    "MEDICAL_RECORD",
    "NOMINEE_DOCUMENT",
]

# Synthetic labelled text samples (12 varied samples per class = 72 total)
SYNTHETIC_SAMPLES: dict[str, list[str]] = {
    "DEATH_CERTIFICATE": [
        "municipal corporation death certificate name of deceased date of death place of death registration number registrar",
        "certificate of death issued by registrar of births and deaths deceased male natural causes cremation ground",
        "death certificate reg no dc 2026 deceased person date of death 14/08/2026 pune maharashtra cause of death cardiac arrest",
        "official death record deceased name age 58 years date of death place of death hospital ward municipal office",
        "vital statistics death certificate registration number date of issue funeral burial details deceased family",
        "registrar births and deaths certificate verifying death event deceased spouse address date of registration",
        "synthetic demo death certificate name of deceased date of death place of death issuing office",
        "death certificate serial number cause of death natural death recorded on date of death municipal register",
        "extract from death register deceased full name father name date of death permanent address registration date",
        "gram panchayat death certificate deceased resident date of death place of death certified copy",
        "certificate of death deceased expired on date of death age at death gender municipal commissioner office",
        "municipal death certificate form registration number deceased name date of issue registrar record",
    ],
    "POLICY_DOCUMENT": [
        "life insurance policy schedule policy number plan name sum assured annual premium start date whole life plan",
        "policy bond life assured policyholder name commencement date maturity date premium frequency active status",
        "insurance policy document term life plan sum assured 2500000 renewal premium grace period policy terms",
        "endowment plan policy schedule policy number lic demo sum assured premium payable maturity benefit",
        "certificate of insurance life cover policy schedule terms and conditions sum assured rider benefit",
        "policy schedule page 1 policy number policyholder date of birth sum assured annual premium active",
        "insurance contract whole life plan policy bond life assured address premium payment term maturity date",
        "group life policy schedule master policy number coverage amount insured member commencement date",
        "money back policy document policy number annual premium mode sum assured bonus eligibility",
        "policy endorsement schedule policy number revision of premium frequency sum assured coverage summary",
        "life insurance policy certificate policyholder name plan details start date maturity benefit clause",
        "policy schedule supplemental coverage details policy number sum assured policy status active",
    ],
    "CLAIM_FORM": [
        "life insurance death claim form policy number claimant name incident date claim amount declaration",
        "claim submission form claimant details relationship to insured policy number date of incident claim amount",
        "insurance claim form maturity claim policy number policyholder bank details signature of claimant",
        "death claim intimation form policy number name of life assured date of death cause claimant contact",
        "claimant statement form claim type death claim amount claimed incident location declaration",
        "critical illness claim form policy number insured diagnosis date hospital bill amount claimed",
        "application for life insurance claim form policy number claimant name relationship spouse declaration",
        "claim settlement request form claimant full name mobile number email policy number claimed sum",
        "filled claim form incident date description of event supporting documents checklist claimant",
        "claim intimation sheet policy number death claim amount requested nominee signature declaration",
        "official claim form section a policy details section b claimant declaration amount requested",
        "synthetic death claim form policy number policyholder name claimant name incident date claim amount",
    ],
    "ID_PROOF": [
        "unique identification authority aadhaar card full name date of birth gender address 12 digit id number",
        "income tax department permanent account number pan card abcde1234f full name father name date of birth",
        "election commission of india voter id card epic number elector name date of birth residential address",
        "republic of india passport surname given name passport number date of birth place of issue expiry date",
        "driving licence transport department full name date of birth blood group licence number validity",
        "government photo identity proof cardholder full name dob address id number verification copy",
        "synthetic pan card sample permanent account number income tax department full name date of birth",
        "aadhaar identity card enrollment number full name year of birth residential address masked id",
        "voter identity card photo id elector serial number assembly constituency full name date of birth",
        "passport bio page identity proof nationality date of birth date of issue passport number",
        "national identity proof document full name date of birth government issued id card front back",
        "kyc identity verification document pan number cardholder name dob signature box id proof",
    ],
    "MEDICAL_RECORD": [
        "hospital discharge summary patient name admission date discharge date diagnosis clinical findings treatment",
        "medical report physician statement patient name presenting complaints laboratory results medication advised",
        "clinical diagnostic report pathology blood test radiology scan doctor remarks patient age gender",
        "attending physician certificate cause of illness patient name treatment period hospital name ward",
        "inpatient medical record admission date diagnosis cardiac evaluation surgery notes discharge advice",
        "emergency department summary patient name vital signs diagnosis clinical treatment hospital record",
        "oncology biopsy medical report histopathology diagnosis consultant doctor patient name hospital",
        "prescription and medical consultation note doctor registration patient name symptoms diagnosis dosage",
        "intensive care unit summary patient name mechanical ventilation clinical course attending physician",
        "medical history summary chronic illness diagnosis treatment dates hospital discharge summary",
        "diagnostic imaging ct scan report radiologist findings patient name hospital date of examination",
        "certified hospital medical record patient name admission date diagnosis discharge summary doctor",
    ],
    "NOMINEE_DOCUMENT": [
        "nominee declaration form beneficiary name relationship to insured share percentage primary nominee policy",
        "nomination consent letter nominee details full name address phone relationship spouse share 100 percent",
        "nominee verification affidavit relationship proof beneficiary of life insurance policy share allocation",
        "change of nominee request form existing nominee new nominee full name relationship percentage share",
        "nominee bank mandate cancelled cheque account holder ifsc code branch account number settlement",
        "passbook copy nominee account holder name bank branch ifsc code micr account number beneficiary",
        "nominee relationship certificate legal heir confirmation spouse child parent share percentage",
        "beneficiary nomination schedule policy number primary nominee contingent nominee percentage share",
        "nominee kyc submission document nominee name relationship id proof last4 bank account ifsc",
        "authorization letter from nominee claiming settlement proceeds bank account number ifsc branch",
        "cancelled cheque bank proof account holder name ifsc code account number nominee settlement",
        "nominee declaration and bank proof beneficiary name relationship to insured share percentage ifsc",
    ],
}


def build_dataset() -> tuple[list[str], list[str]]:
    texts: list[str] = []
    labels: list[str] = []
    for label in LABELS:
        for sample in SYNTHETIC_SAMPLES[label]:
            texts.append(sample)
            labels.append(label)
    return texts, labels


def train_and_evaluate(random_state: int = 42, test_size: float = 0.25) -> dict[str, Any]:
    texts, labels = build_dataset()
    X_train, X_test, y_train, y_test = train_test_split(
        texts,
        labels,
        test_size=test_size,
        random_state=random_state,
        stratify=labels,
    )

    pipeline = Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    min_df=1,
                ),
            ),
            (
                "clf",
                LogisticRegression(
                    max_iter=1000,
                    C=2.0,
                    random_state=random_state,
                ),
            ),
        ]
    )
    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)

    accuracy = float(accuracy_score(y_test, y_pred))
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_test, y_pred, average="macro", zero_division=0
    )
    weighted_p, weighted_r, weighted_f1, _ = precision_recall_fscore_support(
        y_test, y_pred, average="weighted", zero_division=0
    )
    per_class_raw = classification_report(
        y_test, y_pred, labels=LABELS, output_dict=True, zero_division=0
    )
    per_class = [
        {
            "label": label,
            "precision": round(float(per_class_raw[label]["precision"]), 4),
            "recall": round(float(per_class_raw[label]["recall"]), 4),
            "f1_score": round(float(per_class_raw[label]["f1-score"]), 4),
            "support": int(per_class_raw[label]["support"]),
        }
        for label in LABELS
    ]
    cm = confusion_matrix(y_test, y_pred, labels=LABELS).tolist()

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, MODEL_PATH)

    report = {
        "model_name": "Scikit-learn TF-IDF + LogisticRegression",
        "method_code": "sklearn_tfidf_logreg",
        "dataset_note": (
            "Curated synthetic labelled corpus (academic demo only, not real customer records). "
            "Metrics reflect an actual stratified train/test split."
        ),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "total_samples": len(texts),
        "train_samples": len(X_train),
        "test_samples": len(X_test),
        "random_state": random_state,
        "labels": LABELS,
        "accuracy": round(accuracy, 4),
        "macro_precision": round(float(macro_p), 4),
        "macro_recall": round(float(macro_r), 4),
        "macro_f1": round(float(macro_f1), 4),
        "weighted_precision": round(float(weighted_p), 4),
        "weighted_recall": round(float(weighted_r), 4),
        "weighted_f1": round(float(weighted_f1), 4),
        "per_class": per_class,
        "confusion_matrix": cm,
        "model_path": str(MODEL_PATH.relative_to(BACKEND_DIR)).replace("\\", "/"),
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    report = train_and_evaluate()
    print(f"Saved model to: {MODEL_PATH}")
    print(f"Saved evaluation report to: {REPORT_PATH}")
    print(
        f"Test Accuracy={report['accuracy']:.4f} | "
        f"Macro P={report['macro_precision']:.4f} | "
        f"Macro R={report['macro_recall']:.4f} | "
        f"Macro F1={report['macro_f1']:.4f}"
    )


if __name__ == "__main__":
    main()
