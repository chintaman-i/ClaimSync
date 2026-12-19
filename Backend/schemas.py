"""
Pydantic request and response schemas for ClaimSync API.

Preserves existing React frontend contracts (AuthContext.jsx, Login.jsx) and
defines clean schemas for policyholders, policies, nominees, claims, documents,
verification results, and admin review endpoints.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Auth & Health
# ---------------------------------------------------------------------------
class AuthRegisterRequest(BaseModel):
    """
    Request body sent by Login.jsx to POST /api/auth/register.
    Privileged role fields are intentionally ignored; public registration always assigns CLAIMANT.
    """

    email: str | None = Field(default=None, max_length=255)
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    phone: str | None = Field(default=None, max_length=25)

    @field_validator("email", "phone", mode="before")
    @classmethod
    def strip_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def strip_name_text(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()


class UserAuthResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    firebase_uid: str
    email: str
    first_name: str
    last_name: str
    full_name: str
    phone: str | None = None
    role_id: int
    role_code: str
    role_name: str
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    firebase_configured: bool
    database_configured: bool
    note: str | None = None


# ---------------------------------------------------------------------------
# Policyholders (Customers)
# ---------------------------------------------------------------------------
class PolicyholderCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    user_id: int | None = None
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=25)
    address: str | None = None
    id_proof_type: str | None = Field(default=None, max_length=50)
    id_proof_last4: str | None = Field(default=None, max_length=10)
    kyc_status: str = Field(default="PENDING", pattern="^(PENDING|VERIFIED|REJECTED)$")


class PolicyholderUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    user_id: int | None = None
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=25)
    address: str | None = None
    id_proof_type: str | None = Field(default=None, max_length=50)
    id_proof_last4: str | None = Field(default=None, max_length=10)
    kyc_status: str | None = Field(default=None, pattern="^(PENDING|VERIFIED|REJECTED)$")


class PolicyholderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    holder_code: str
    user_id: int | None = None
    full_name: str
    date_of_birth: date | None = None
    gender: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    id_proof_type: str | None = None
    id_proof_last4: str | None = None
    kyc_status: str
    active_policies: int = 0
    created_at: datetime


# ---------------------------------------------------------------------------
# Policies
# ---------------------------------------------------------------------------
class PolicyCreate(BaseModel):
    policy_number: str = Field(..., min_length=3, max_length=64)
    policyholder_id: int
    plan_name: str = Field(..., min_length=2, max_length=150)
    policy_type: str = Field(default="Whole Life Plan", max_length=80)
    sum_assured: Decimal = Field(..., gt=0)
    premium_amount: Decimal | None = Field(default=None, ge=0)
    premium_frequency: str | None = Field(default="ANNUAL", max_length=30)
    start_date: date
    maturity_date: date | None = None
    status: str = Field(
        default="ACTIVE",
        pattern="^(ACTIVE|LAPSED|MATURED|SURRENDERED|CLAIMED|CANCELLED)$",
    )


class PolicyUpdate(BaseModel):
    plan_name: str | None = Field(default=None, min_length=2, max_length=150)
    policy_type: str | None = Field(default=None, max_length=80)
    sum_assured: Decimal | None = Field(default=None, gt=0)
    premium_amount: Decimal | None = Field(default=None, ge=0)
    premium_frequency: str | None = Field(default=None, max_length=30)
    maturity_date: date | None = None
    status: str | None = Field(
        default=None,
        pattern="^(ACTIVE|LAPSED|MATURED|SURRENDERED|CLAIMED|CANCELLED)$",
    )


class PolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    policy_number: str
    policyholder_id: int
    policyholder_name: str | None = None
    plan_name: str
    policy_type: str
    sum_assured: Decimal
    premium_amount: Decimal | None = None
    premium_frequency: str | None = None
    start_date: date
    maturity_date: date | None = None
    status: str
    user_relationship: str | None = None
    created_at: datetime


class PolicyLinkRequest(BaseModel):
    link_type: str = Field(default="POLICYHOLDER", pattern="^(POLICYHOLDER|NOMINEE)$")
    policy_number: str = Field(..., min_length=3, max_length=64)
    policyholder_name: str = Field(..., min_length=2, max_length=200)
    date_of_birth: date
    phone: str = Field(..., min_length=7, max_length=25)
    # Optional fields required only when link_type == "NOMINEE"
    nominee_name: str | None = Field(default=None, max_length=200)
    nominee_phone: str | None = Field(default=None, max_length=25)
    nominee_date_of_birth: date | None = None

    @field_validator("policy_number", "policyholder_name", "phone", mode="before")
    @classmethod
    def strip_link_fields(cls, value: object) -> str:
        return str(value or "").strip()

    @field_validator("nominee_name", "nominee_phone", mode="before")
    @classmethod
    def strip_optional_nominee_fields(cls, value: object) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("link_type", mode="before")
    @classmethod
    def normalize_link_type(cls, value: object) -> str:
        cleaned = str(value or "POLICYHOLDER").strip().upper()
        return cleaned or "POLICYHOLDER"


class PolicyLinkResponse(BaseModel):
    message: str
    relationship: str
    policy: PolicyResponse
    nominee: "NomineeResponse | None" = None


class FollowupCreateRequest(BaseModel):
    claim_id: str | int
    title: str = Field(..., min_length=3, max_length=100)
    remarks: str | None = None
    due_date: date | None = None


# ---------------------------------------------------------------------------
# Nominees
# ---------------------------------------------------------------------------
class NomineeCreate(BaseModel):
    policy_id: int
    user_id: int | None = None
    full_name: str = Field(..., min_length=2, max_length=200)
    relationship_to_insured: str = Field(..., min_length=2, max_length=60)
    date_of_birth: date | None = None
    phone: str | None = Field(default=None, max_length=25)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = None
    id_proof_type: str | None = Field(default=None, max_length=50)
    id_proof_last4: str | None = Field(default=None, max_length=10)
    share_percentage: Decimal = Field(default=Decimal("100.00"), gt=0, le=100)
    is_primary: bool = True


class NomineeUpdate(BaseModel):
    user_id: int | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    relationship_to_insured: str | None = Field(default=None, min_length=2, max_length=60)
    date_of_birth: date | None = None
    phone: str | None = Field(default=None, max_length=25)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = None
    id_proof_type: str | None = Field(default=None, max_length=50)
    id_proof_last4: str | None = Field(default=None, max_length=10)
    share_percentage: Decimal | None = Field(default=None, gt=0, le=100)
    is_primary: bool | None = None


class ClaimantOptionResponse(BaseModel):
    """Minimal safe claimant account projection for the Add Nominee dropdown."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str


class NomineeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    policy_id: int
    user_id: int | None = None
    full_name: str
    relationship_to_insured: str
    date_of_birth: date | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    id_proof_type: str | None = None
    id_proof_last4: str | None = None
    share_percentage: Decimal
    is_primary: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# Lookups & Claims
# ---------------------------------------------------------------------------
class ClaimTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None = None


class DocumentTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None = None
    expected_fields: list[str] | dict[str, Any] | None = None


class ClaimCreate(BaseModel):
    policy_id: int | None = None
    policy_number: str | None = Field(default=None, max_length=64)
    claim_type_id: int | None = None
    claim_type_code: str | None = Field(default="DEATH", max_length=40)
    nominee_id: int | None = None
    incident_date: date | None = None
    claim_amount: Decimal = Field(..., gt=0)
    description: str | None = None
    intake_notes: str | None = None
    submit_immediately: bool = False


class ClaimDraftUpdate(BaseModel):
    incident_date: date | None = None
    claim_amount: Decimal | None = Field(default=None, gt=0)
    description: str | None = None
    intake_notes: str | None = None


class ClaimStatusUpdateRequest(BaseModel):
    status: str = Field(
        ...,
        pattern="^(SUBMITTED|PENDING_DOCUMENTS|UNDER_REVIEW|ADDITIONAL_INFO_REQUIRED|APPROVED|REJECTED|SETTLED)$",
    )
    remarks: str | None = None
    decision_reason: str | None = None


class ClaimAssignRequest(BaseModel):
    assigned_officer_id: int | None = None
    remarks: str | None = None


class ClaimStatusHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    claim_id: int
    changed_by_user_id: int | None = None
    changed_by_name: str | None = None
    previous_status: str | None = None
    new_status: str
    action: str
    actor_role: str | None = None
    remarks: str | None = None
    is_ai_note: bool
    created_at: datetime


class VerificationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    claim_id: int
    document_id: int | None = None
    check_category: str
    check_name: str
    expected_value: str | None = None
    extracted_value: str | None = None
    ocr_confidence: Decimal | None = None
    classification_confidence: Decimal | None = None
    similarity_score: Decimal | None = None
    verification_confidence: Decimal | None = None
    verification_status: str
    severity: str
    explanation: str | None = None
    is_human_reviewed: bool
    checked_at: datetime


class DocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    claim_id: int
    claim_number: str | None = None
    original_filename: str
    file_extension: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    declared_document_type_id: int | None = None
    classified_document_type_id: int | None = None
    document_type_name: str | None = None
    ocr_status: str
    ocr_confidence: Decimal | None = None
    classification_confidence: Decimal | None = None
    is_duplicate: bool
    duplicate_of_document_id: int | None = None
    is_suspicious: bool
    uploaded_at: datetime


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    claim_number: str
    policy_id: int
    policy_number: str | None = None
    policyholder_id: int
    policyholder_name: str | None = None
    claimant_user_id: int
    nominee_id: int | None = None
    claim_type_id: int
    claim_type_name: str | None = None
    assigned_officer_id: int | None = None
    assigned_officer_name: str | None = None
    incident_date: date | None = None
    claim_amount: Decimal
    description: str | None = None
    intake_notes: str | None = None
    status: str
    priority: str
    completeness_score: Decimal
    missing_document_count: int
    has_suspicious_flags: bool
    admin_remarks: str | None = None
    decided_by_user_id: int | None = None
    decided_at: datetime | None = None
    decision_reason: str | None = None
    submitted_at: datetime | None = None
    reviewed_at: datetime | None = None
    created_at: datetime


class ClaimDetailResponse(ClaimResponse):
    documents: list[DocumentSummaryResponse] = []
    verification_results: list[VerificationResultResponse] = []
    status_history: list[ClaimStatusHistoryResponse] = []


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------
class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role_code: str
    role_name: str
    description: str | None = None


class AdminUserCreateRequest(BaseModel):
    """
    Request body for POST /api/admin/users.

    If initial_password is provided, it is forwarded ONLY to Firebase Admin SDK
    and is NEVER stored or logged in PostgreSQL. If omitted, the user sets a
    password using the existing Firebase password-reset flow.
    """

    email: str = Field(..., min_length=5, max_length=255)
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    phone: str | None = Field(default=None, max_length=25)
    role_code: str = Field(..., min_length=1, max_length=40)
    initial_password: str | None = Field(default=None, min_length=6, max_length=128)

    @field_validator("email", "phone", "initial_password", mode="before")
    @classmethod
    def strip_optional_admin_fields(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def strip_admin_names(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("role_code", mode="before")
    @classmethod
    def normalize_role_code(cls, value: object) -> str:
        return str(value or "").strip().upper()


class AdminUserCreateResponse(UserAuthResponse):
    message: str


class AdminUserRoleUpdateRequest(BaseModel):
    role_code: str = Field(..., min_length=1, max_length=40)

    @field_validator("role_code", mode="before")
    @classmethod
    def normalize_role_code(cls, value: object) -> str:
        return str(value or "").strip().upper()


class AdminUserStatusUpdateRequest(BaseModel):
    is_active: bool


PolicyLinkResponse.model_rebuild()
