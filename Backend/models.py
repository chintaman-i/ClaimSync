"""
SQLAlchemy 2.x ORM models for ClaimSync (PostgreSQL 19 — 17 Core Tables).

Tables:
 1. roles                            - Canonical role lookup (SUPER_ADMIN, ADMIN, CLAIMS_OFFICER, VERIFIER, CLAIMANT)
 2. users                            - Firebase-synced accounts (NO password columns)
 3. policyholders                    - Insured individuals (decoupled from login accounts)
 4. policies                         - Life insurance policies owned by policyholders
 5. nominees                         - Beneficiaries linked to policies
 6. claim_types                      - Claim category lookup (DEATH, MATURITY, CRITICAL_ILLNESS, ...)
 7. document_types                   - Document category lookup with expected fields (JSONB)
 8. claim_type_document_requirements - Required/optional documents per claim type
 9. claims                           - Claims with DRAFT support, verifier assignment, recommendations & DB-enforced human decisions
10. documents                        - Uploaded files, hashes, duplicate & suspicious flags
11. ocr_results                      - Normalized OCR run history (single is_latest via partial unique index)
12. extracted_fields                 - Normalized extracted key/value fields per OCR run
13. document_analysis                - Classification, duplicate & suspicious summary per document
14. verification_results             - Rule-based verification checks & human review metadata (decision-support only)
15. claim_status_history             - Audit trail of claim status transitions & review notes
16. audit_logs                       - Append-only system, RBAC, and security audit trail
17. system_settings                  - Persistent SYSTEM and OPERATIONAL configuration settings

Key Integrity Guarantees:
- Composite FKs prevent cross-policy, cross-policyholder, cross-document, and cross-claim mismatches.
- OCR confidence, classification confidence, similarity score, and verification confidence are kept separate.
- AI results are decision-support only; PostgreSQL CHECK constraint requires human user & timestamp for
  APPROVED, REJECTED, or SETTLED claims.
- Duplicate uploads are accepted and flagged for human review (never silently rejected).
- When updating OCR history, lock the parent documents row with SELECT ... FOR UPDATE inside a single
  transaction before flipping is_latest=FALSE and inserting the new is_latest=TRUE row.
- Nominee share percentages must also be validated at application level so SUM <= 100.00% per policy.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp for TIMESTAMPTZ columns."""
    return datetime.now(timezone.utc)


def _identity_pk() -> Mapped[int]:
    return mapped_column(
        Integer,
        Identity(always=False),
        primary_key=True,
    )


def _confidence_check(column_name: str, constraint_name: str) -> CheckConstraint:
    return CheckConstraint(
        f"{column_name} IS NULL OR ({column_name} >= 0 AND {column_name} <= 100)",
        name=constraint_name,
    )


# ---------------------------------------------------------------------------
# 1. roles
# ---------------------------------------------------------------------------
class Role(Base):
    """Canonical RBAC roles (seeded with SUPER_ADMIN, ADMIN, CLAIMS_OFFICER, VERIFIER, CLAIMANT)."""

    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("role_code", name="uq_roles_role_code"),
    )

    id: Mapped[int] = _identity_pk()
    role_code: Mapped[str] = mapped_column(String(40), nullable=False)
    role_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    users: Mapped[list["User"]] = relationship("User", back_populates="role")


# ---------------------------------------------------------------------------
# 2. users
# ---------------------------------------------------------------------------
class User(Base):
    """
    Firebase-authenticated users synced to PostgreSQL.

    Credentials are managed exclusively by Firebase Authentication.
    No password or password_hash column is stored here.
    """

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("firebase_uid", name="uq_users_firebase_uid"),
        UniqueConstraint("email", name="uq_users_email"),
        Index("ix_users_role_id", "role_id"),
    )

    id: Mapped[int] = _identity_pk()
    firebase_uid: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    last_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    full_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    phone: Mapped[str | None] = mapped_column(String(25), nullable=True)
    role_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    # Relationships
    role: Mapped["Role"] = relationship("Role", back_populates="users")
    policyholder_profile: Mapped["Policyholder | None"] = relationship(
        "Policyholder", back_populates="user", uselist=False
    )
    nominee_links: Mapped[list["Nominee"]] = relationship("Nominee", back_populates="user")
    submitted_claims: Mapped[list["Claim"]] = relationship(
        "Claim", back_populates="claimant_user", foreign_keys="Claim.claimant_user_id"
    )
    assigned_claims: Mapped[list["Claim"]] = relationship(
        "Claim", back_populates="assigned_officer", foreign_keys="Claim.assigned_officer_id"
    )
    assigned_verifications: Mapped[list["Claim"]] = relationship(
        "Claim", back_populates="assigned_verifier", foreign_keys="Claim.assigned_verifier_id"
    )
    recommended_claims: Mapped[list["Claim"]] = relationship(
        "Claim", back_populates="recommended_by_user", foreign_keys="Claim.recommended_by_user_id"
    )
    decided_claims: Mapped[list["Claim"]] = relationship(
        "Claim", back_populates="decided_by_user", foreign_keys="Claim.decided_by_user_id"
    )
    reviewed_verification_results: Mapped[list["VerificationResult"]] = relationship(
        "VerificationResult",
        back_populates="reviewed_by_user",
        foreign_keys="VerificationResult.reviewed_by_user_id",
    )
    uploaded_documents: Mapped[list["Document"]] = relationship(
        "Document", back_populates="uploaded_by", foreign_keys="Document.uploaded_by_user_id"
    )
    status_history_entries: Mapped[list["ClaimStatusHistory"]] = relationship(
        "ClaimStatusHistory",
        back_populates="changed_by",
        foreign_keys="ClaimStatusHistory.changed_by_user_id",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog", back_populates="actor", foreign_keys="AuditLog.actor_user_id"
    )
    updated_settings: Mapped[list["SystemSetting"]] = relationship(
        "SystemSetting",
        back_populates="updated_by",
        foreign_keys="SystemSetting.updated_by_user_id",
    )

    @property
    def role_code(self) -> str:
        """Canonical uppercase role code (e.g., 'CLAIMANT', 'ADMIN')."""
        return self.role.role_code if self.role is not None else ""

    @property
    def role_name(self) -> str:
        """Human-readable role name expected by React AuthContext.jsx."""
        return self.role.role_name if self.role is not None else ""


# ---------------------------------------------------------------------------
# 3. policyholders
# ---------------------------------------------------------------------------
class Policyholder(Base):
    """Insured individuals — decoupled from Firebase login accounts."""

    __tablename__ = "policyholders"
    __table_args__ = (
        UniqueConstraint("holder_code", name="uq_policyholders_holder_code"),
        UniqueConstraint("user_id", name="uq_policyholders_user_id"),
        CheckConstraint(
            "kyc_status IN ('PENDING', 'VERIFIED', 'REJECTED')",
            name="ck_policyholders_kyc_status",
        ),
        Index("ix_policyholders_full_name", "full_name"),
        Index("ix_policyholders_email", "email"),
    )

    id: Mapped[int] = _identity_pk()
    holder_code: Mapped[str] = mapped_column(String(40), nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(25), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    id_proof_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    id_proof_last4: Mapped[str | None] = mapped_column(String(10), nullable=True)
    kyc_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    # Relationships
    user: Mapped["User | None"] = relationship("User", back_populates="policyholder_profile")
    policies: Mapped[list["Policy"]] = relationship("Policy", back_populates="policyholder")
    claims: Mapped[list["Claim"]] = relationship(
        "Claim",
        primaryjoin="Policyholder.id == foreign(Claim.policyholder_id)",
        back_populates="policyholder",
        viewonly=True,
    )


# ---------------------------------------------------------------------------
# 4. policies
# ---------------------------------------------------------------------------
class Policy(Base):
    """Life insurance policy owned by a Policyholder."""

    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint("policy_number", name="uq_policies_policy_number"),
        UniqueConstraint("id", "policyholder_id", name="uq_policies_id_policyholder"),
        CheckConstraint("sum_assured > 0", name="ck_policies_sum_assured_positive"),
        CheckConstraint(
            "premium_amount IS NULL OR premium_amount >= 0",
            name="ck_policies_premium_non_negative",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'LAPSED', 'MATURED', 'SURRENDERED', 'CLAIMED', 'CANCELLED')",
            name="ck_policies_status",
        ),
        Index("ix_policies_policyholder_id", "policyholder_id"),
        Index("ix_policies_status", "status"),
    )

    id: Mapped[int] = _identity_pk()
    policy_number: Mapped[str] = mapped_column(String(64), nullable=False)
    policyholder_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("policyholders.id", ondelete="RESTRICT"), nullable=False
    )
    plan_name: Mapped[str] = mapped_column(String(150), nullable=False)
    policy_type: Mapped[str] = mapped_column(String(80), nullable=False, default="Whole Life Plan")
    sum_assured: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    premium_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    premium_frequency: Mapped[str | None] = mapped_column(String(30), nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    maturity_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    # Relationships
    policyholder: Mapped["Policyholder"] = relationship("Policyholder", back_populates="policies")
    nominees: Mapped[list["Nominee"]] = relationship(
        "Nominee", back_populates="policy", cascade="all, delete-orphan"
    )
    claims: Mapped[list["Claim"]] = relationship(
        "Claim",
        back_populates="policy",
        foreign_keys="[Claim.policy_id, Claim.policyholder_id]",
        overlaps="policyholder,claims",
    )


# ---------------------------------------------------------------------------
# 5. nominees
# ---------------------------------------------------------------------------
class Nominee(Base):
    """
    Beneficiary associated with a policy.

    Note: Application code must lock the parent policy row (SELECT ... FOR UPDATE)
    and verify SUM(share_percentage) <= 100.00% across all nominees on that policy.
    """

    __tablename__ = "nominees"
    __table_args__ = (
        UniqueConstraint("id", "policy_id", name="uq_nominees_id_policy"),
        CheckConstraint(
            "share_percentage > 0 AND share_percentage <= 100",
            name="ck_nominees_share_range",
        ),
        Index("ix_nominees_policy_id", "policy_id"),
        Index("ix_nominees_user_id", "user_id"),
    )

    id: Mapped[int] = _identity_pk()
    policy_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("policies.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    relationship_to_insured: Mapped[str] = mapped_column(String(60), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(25), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    id_proof_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    id_proof_last4: Mapped[str | None] = mapped_column(String(10), nullable=True)
    share_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("100.00")
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    # Relationships
    policy: Mapped["Policy"] = relationship("Policy", back_populates="nominees")
    user: Mapped["User | None"] = relationship("User", back_populates="nominee_links")
    claims: Mapped[list["Claim"]] = relationship(
        "Claim",
        back_populates="nominee",
        foreign_keys="[Claim.nominee_id, Claim.policy_id]",
        overlaps="claims,policy",
    )


# ---------------------------------------------------------------------------
# 6. claim_types
# ---------------------------------------------------------------------------
class ClaimType(Base):
    """Lookup table of supported claim categories (e.g., DEATH, MATURITY)."""

    __tablename__ = "claim_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_claim_types_code"),
        UniqueConstraint("name", name="uq_claim_types_name"),
    )

    id: Mapped[int] = _identity_pk()
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    document_requirements: Mapped[list["ClaimTypeDocumentRequirement"]] = relationship(
        "ClaimTypeDocumentRequirement",
        back_populates="claim_type",
        cascade="all, delete-orphan",
    )
    claims: Mapped[list["Claim"]] = relationship("Claim", back_populates="claim_type")


# ---------------------------------------------------------------------------
# 7. document_types
# ---------------------------------------------------------------------------
class DocumentType(Base):
    """Lookup table of document categories and expected extractable fields."""

    __tablename__ = "document_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_document_types_code"),
        UniqueConstraint("name", name="uq_document_types_name"),
    )

    id: Mapped[int] = _identity_pk()
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_fields: Mapped[list[str] | dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    claim_requirements: Mapped[list["ClaimTypeDocumentRequirement"]] = relationship(
        "ClaimTypeDocumentRequirement", back_populates="document_type"
    )


# ---------------------------------------------------------------------------
# 8. claim_type_document_requirements
# ---------------------------------------------------------------------------
class ClaimTypeDocumentRequirement(Base):
    """Maps each claim type to required/optional document types for completeness checks."""

    __tablename__ = "claim_type_document_requirements"
    __table_args__ = (
        UniqueConstraint(
            "claim_type_id",
            "document_type_id",
            name="uq_ctdr_claim_type_doc_type",
        ),
        CheckConstraint("display_order >= 1", name="ck_ctdr_display_order_positive"),
    )

    id: Mapped[int] = _identity_pk()
    claim_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("claim_types.id", ondelete="CASCADE"), nullable=False
    )
    document_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("document_types.id", ondelete="RESTRICT"), nullable=False
    )
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    claim_type: Mapped["ClaimType"] = relationship(
        "ClaimType", back_populates="document_requirements"
    )
    document_type: Mapped["DocumentType"] = relationship(
        "DocumentType", back_populates="claim_requirements"
    )


# ---------------------------------------------------------------------------
# 9. claims
# ---------------------------------------------------------------------------
class Claim(Base):
    """
    Insurance claim with DRAFT workflow support and strict cross-entity FKs.

    - (policy_id, policyholder_id) -> policies(id, policyholder_id)
    - (nominee_id, policy_id) -> nominees(id, policy_id) ON DELETE SET NULL (nominee_id)
    - Final decisions (APPROVED/REJECTED/SETTLED) require decided_by_user_id and decided_at.
    """

    __tablename__ = "claims"
    __table_args__ = (
        UniqueConstraint("claim_number", name="uq_claims_claim_number"),
        ForeignKeyConstraint(
            ["policy_id", "policyholder_id"],
            ["policies.id", "policies.policyholder_id"],
            name="fk_claims_policy_policyholder",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["nominee_id", "policy_id"],
            ["nominees.id", "nominees.policy_id"],
            name="fk_claims_nominee_policy",
            ondelete="SET NULL (nominee_id)",
        ),
        CheckConstraint("claim_amount > 0", name="ck_claims_amount_positive"),
        _confidence_check("completeness_score", "ck_claims_completeness_range"),
        CheckConstraint(
            "missing_document_count >= 0",
            name="ck_claims_missing_doc_count_non_negative",
        ),
        CheckConstraint(
            "status IN ("
            "'DRAFT', 'SUBMITTED', 'PENDING_DOCUMENTS', 'UNDER_REVIEW', "
            "'ADDITIONAL_INFO_REQUIRED', 'APPROVED', 'REJECTED', 'SETTLED'"
            ")",
            name="ck_claims_status",
        ),
        CheckConstraint(
            "priority IN ('HIGH', 'MEDIUM', 'NORMAL')",
            name="ck_claims_priority",
        ),
        CheckConstraint(
            "status = 'DRAFT' OR submitted_at IS NOT NULL",
            name="ck_claims_submitted_at_required",
        ),
        CheckConstraint(
            "status NOT IN ('APPROVED', 'REJECTED', 'SETTLED') OR "
            "(decided_by_user_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="ck_claims_human_decision_required",
        ),
        CheckConstraint(
            "recommended_action IS NULL OR recommended_action IN ("
            "'APPROVE', 'REJECT', 'REQUEST_DOCUMENTS', 'ESCALATE'"
            ")",
            name="ck_claims_recommended_action",
        ),
        Index("ix_claims_policy_id", "policy_id"),
        Index("ix_claims_claimant_status", "claimant_user_id", "status"),
        Index("ix_claims_status", "status"),
        Index("ix_claims_assigned_officer", "assigned_officer_id"),
        Index("ix_claims_assigned_verifier", "assigned_verifier_id"),
    )

    id: Mapped[int] = _identity_pk()
    claim_number: Mapped[str] = mapped_column(String(50), nullable=False)
    policy_id: Mapped[int] = mapped_column(Integer, nullable=False)
    policyholder_id: Mapped[int] = mapped_column(Integer, nullable=False)
    claimant_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    nominee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    claim_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("claim_types.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_officer_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_verifier_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    incident_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    claim_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    intake_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="NORMAL")
    completeness_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    missing_document_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    has_suspicious_flags: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    admin_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Officer recommendation fields (decision-support only; never finalize claim status)
    recommended_action: Mapped[str | None] = mapped_column(String(30), nullable=True)
    recommended_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    recommended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recommendation_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    decided_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    # Relationships
    policy: Mapped["Policy"] = relationship(
        "Policy",
        back_populates="claims",
        foreign_keys=[policy_id, policyholder_id],
        overlaps="claims,nominee",
    )
    policyholder: Mapped["Policyholder"] = relationship(
        "Policyholder",
        primaryjoin="foreign(Claim.policyholder_id) == Policyholder.id",
        back_populates="claims",
        viewonly=True,
    )
    claimant_user: Mapped["User"] = relationship(
        "User", back_populates="submitted_claims", foreign_keys=[claimant_user_id]
    )
    nominee: Mapped["Nominee | None"] = relationship(
        "Nominee",
        back_populates="claims",
        foreign_keys=[nominee_id, policy_id],
        overlaps="policy,claims",
    )
    claim_type: Mapped["ClaimType"] = relationship("ClaimType", back_populates="claims")
    assigned_officer: Mapped["User | None"] = relationship(
        "User", back_populates="assigned_claims", foreign_keys=[assigned_officer_id]
    )
    assigned_verifier: Mapped["User | None"] = relationship(
        "User", back_populates="assigned_verifications", foreign_keys=[assigned_verifier_id]
    )
    recommended_by_user: Mapped["User | None"] = relationship(
        "User", back_populates="recommended_claims", foreign_keys=[recommended_by_user_id]
    )
    decided_by_user: Mapped["User | None"] = relationship(
        "User", back_populates="decided_claims", foreign_keys=[decided_by_user_id]
    )
    documents: Mapped[list["Document"]] = relationship(
        "Document", back_populates="claim", cascade="all, delete-orphan"
    )
    verification_results: Mapped[list["VerificationResult"]] = relationship(
        "VerificationResult",
        back_populates="claim",
        cascade="all, delete-orphan",
        overlaps="document,verification_results",
    )
    status_history: Mapped[list["ClaimStatusHistory"]] = relationship(
        "ClaimStatusHistory",
        back_populates="claim",
        cascade="all, delete-orphan",
        order_by="ClaimStatusHistory.created_at",
    )


# ---------------------------------------------------------------------------
# 10. documents
# ---------------------------------------------------------------------------
class Document(Base):
    """
    Uploaded supporting claim document.

    Duplicate uploads are accepted (unique UUID stored_filename prevents file
    overwrite) and flagged for human review via is_duplicate / duplicate_of_document_id.
    duplicate_of_document_id may reference either the same claim or another claim
    to detect cross-claim duplicate submissions.
    """

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("stored_filename", name="uq_documents_stored_filename"),
        UniqueConstraint("id", "claim_id", name="uq_documents_id_claim"),
        CheckConstraint("file_size_bytes > 0", name="ck_documents_file_size_positive"),
        CheckConstraint(
            "ocr_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED', 'UNREADABLE')",
            name="ck_documents_ocr_status",
        ),
        Index("ix_documents_claim_id", "claim_id"),
        Index("ix_documents_sha256_hash", "sha256_hash"),
        Index("ix_documents_claim_classified", "claim_id", "classified_document_type_id"),
        Index("ix_documents_flags", "is_duplicate", "is_suspicious"),
    )

    id: Mapped[int] = _identity_pk()
    claim_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("claims.id", ondelete="CASCADE"), nullable=False
    )
    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    declared_document_type_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("document_types.id", ondelete="SET NULL"), nullable=True
    )
    classified_document_type_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("document_types.id", ondelete="SET NULL"), nullable=True
    )

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(10), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duplicate_of_document_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    is_suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ocr_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    # Relationships
    claim: Mapped["Claim"] = relationship("Claim", back_populates="documents")
    uploaded_by: Mapped["User | None"] = relationship(
        "User", back_populates="uploaded_documents", foreign_keys=[uploaded_by_user_id]
    )
    declared_document_type: Mapped["DocumentType | None"] = relationship(
        "DocumentType", foreign_keys=[declared_document_type_id]
    )
    classified_document_type: Mapped["DocumentType | None"] = relationship(
        "DocumentType", foreign_keys=[classified_document_type_id]
    )
    duplicate_of: Mapped["Document | None"] = relationship(
        "Document", remote_side=[id], foreign_keys=[duplicate_of_document_id]
    )
    ocr_results: Mapped[list["OcrResult"]] = relationship(
        "OcrResult", back_populates="document", cascade="all, delete-orphan"
    )
    analysis: Mapped["DocumentAnalysis | None"] = relationship(
        "DocumentAnalysis",
        back_populates="document",
        uselist=False,
        cascade="all, delete-orphan",
        foreign_keys="[DocumentAnalysis.document_id, DocumentAnalysis.claim_id]",
    )
    verification_results: Mapped[list["VerificationResult"]] = relationship(
        "VerificationResult",
        back_populates="document",
        foreign_keys="[VerificationResult.document_id, VerificationResult.claim_id]",
        overlaps="claim,verification_results",
    )


# ---------------------------------------------------------------------------
# 11. ocr_results
# ---------------------------------------------------------------------------
class OcrResult(Base):
    """
    Normalized OCR run history per document.

    Concurrency rule:
    Before updating OCR history for a document, lock the parent documents row
    using SELECT ... FOR UPDATE, set previous is_latest=FALSE, flush, insert
    the new row with is_latest=TRUE, and commit inside a single transaction.
    """

    __tablename__ = "ocr_results"
    __table_args__ = (
        UniqueConstraint("id", "document_id", name="uq_ocr_results_id_document"),
        Index(
            "uq_ocr_results_single_latest",
            "document_id",
            unique=True,
            postgresql_where=text("is_latest = TRUE"),
        ),
        Index("ix_ocr_results_document_latest", "document_id", "is_latest"),
        _confidence_check("ocr_confidence", "ck_ocr_results_confidence_range"),
        CheckConstraint("page_count >= 1", name="ck_ocr_results_page_count_positive"),
        CheckConstraint(
            "ocr_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED', 'UNREADABLE')",
            name="ck_ocr_results_status",
        ),
    )

    id: Mapped[int] = _identity_pk()
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    engine_name: Mapped[str] = mapped_column(String(50), nullable=False, default="tesseract")
    ocr_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    cleaned_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ocr_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    processed_image_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    processing_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    # Relationships
    document: Mapped["Document"] = relationship("Document", back_populates="ocr_results")
    extracted_fields: Mapped[list["ExtractedField"]] = relationship(
        "ExtractedField",
        back_populates="ocr_result",
        cascade="all, delete-orphan",
        foreign_keys="[ExtractedField.ocr_result_id, ExtractedField.document_id]",
    )


# ---------------------------------------------------------------------------
# 12. extracted_fields
# ---------------------------------------------------------------------------
class ExtractedField(Base):
    """Normalized key/value fields extracted from a specific OCR run."""

    __tablename__ = "extracted_fields"
    __table_args__ = (
        ForeignKeyConstraint(
            ["ocr_result_id", "document_id"],
            ["ocr_results.id", "ocr_results.document_id"],
            name="fk_extracted_fields_ocr_document",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "ocr_result_id",
            "field_name",
            name="uq_extracted_fields_ocr_field",
        ),
        _confidence_check("ocr_confidence", "ck_extracted_fields_ocr_conf_range"),
        Index("ix_extracted_fields_doc_name", "document_id", "field_name"),
    )

    id: Mapped[int] = _identity_pk()
    document_id: Mapped[int] = mapped_column(Integer, nullable=False)
    ocr_result_id: Mapped[int] = mapped_column(Integer, nullable=False)
    field_name: Mapped[str] = mapped_column(String(80), nullable=False)
    field_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(50), nullable=False, default="regex")
    ocr_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    is_missing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_unreadable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    # Relationships
    ocr_result: Mapped["OcrResult"] = relationship(
        "OcrResult",
        back_populates="extracted_fields",
        foreign_keys=[ocr_result_id, document_id],
    )


# ---------------------------------------------------------------------------
# 13. document_analysis
# ---------------------------------------------------------------------------
class DocumentAnalysis(Base):
    """
    Document-level classification, duplicate & suspicious-flag summary.

    Both document_id and matched_document_id use composite FKs scoped to claim_id
    so analysis rows cannot reference documents from another claim.
    """

    __tablename__ = "document_analysis"
    __table_args__ = (
        UniqueConstraint("document_id", name="uq_document_analysis_document_id"),
        ForeignKeyConstraint(
            ["document_id", "claim_id"],
            ["documents.id", "documents.claim_id"],
            name="fk_doc_analysis_document_claim",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["matched_document_id", "claim_id"],
            ["documents.id", "documents.claim_id"],
            name="fk_doc_analysis_matched_doc_claim",
            ondelete="SET NULL (matched_document_id)",
        ),
        _confidence_check("classification_confidence", "ck_doc_analysis_cls_conf_range"),
        _confidence_check("ocr_confidence", "ck_doc_analysis_ocr_conf_range"),
        _confidence_check("similarity_score", "ck_doc_analysis_similarity_range"),
        CheckConstraint(
            "analysis_status IN ('PENDING', 'COMPLETED', 'FAILED', 'NEEDS_REVIEW')",
            name="ck_doc_analysis_status",
        ),
        Index("ix_doc_analysis_claim_id", "claim_id"),
        Index(
            "ix_doc_analysis_flags",
            "is_suspicious",
            "is_exact_duplicate",
            "is_near_duplicate",
        ),
    )

    id: Mapped[int] = _identity_pk()
    document_id: Mapped[int] = mapped_column(Integer, nullable=False)
    claim_id: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_document_type_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("document_types.id", ondelete="SET NULL"), nullable=True
    )
    classification_method: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Kept explicitly separate
    classification_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    ocr_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    similarity_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    is_exact_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_near_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    matched_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    suspicious_flags: Mapped[list[str] | dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    missing_required_fields: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    analysis_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="analysis",
        foreign_keys=[document_id, claim_id],
        overlaps="matched_document",
    )
    matched_document: Mapped["Document | None"] = relationship(
        "Document",
        foreign_keys=[matched_document_id, claim_id],
        overlaps="analysis,document",
    )
    predicted_document_type: Mapped["DocumentType | None"] = relationship(
        "DocumentType", foreign_keys=[predicted_document_type_id]
    )


# ---------------------------------------------------------------------------
# 14. verification_results
# ---------------------------------------------------------------------------
class VerificationResult(Base):
    """
    Individual rule-based verification check (decision-support only).

    Keeps ocr_confidence, classification_confidence, similarity_score, and
    verification_confidence strictly separate. Never auto-approves or auto-rejects.
    """

    __tablename__ = "verification_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "claim_id"],
            ["documents.id", "documents.claim_id"],
            name="fk_verification_document_claim",
            ondelete="SET NULL (document_id)",
        ),
        _confidence_check("ocr_confidence", "ck_verification_ocr_conf_range"),
        _confidence_check("classification_confidence", "ck_verification_cls_conf_range"),
        _confidence_check("similarity_score", "ck_verification_similarity_range"),
        _confidence_check("verification_confidence", "ck_verification_conf_range"),
        CheckConstraint(
            "verification_status IN ("
            "'PENDING', 'MATCH', 'PARTIAL_MATCH', 'MISMATCH', 'MISSING', "
            "'UNREADABLE', 'DUPLICATE', 'SUSPICIOUS', 'NEEDS_REVIEW'"
            ")",
            name="ck_verification_status",
        ),
        CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL')",
            name="ck_verification_severity",
        ),
        Index("ix_verification_claim_status", "claim_id", "verification_status"),
        Index("ix_verification_document_id", "document_id"),
        Index("ix_verification_reviewed_by", "reviewed_by_user_id"),
    )

    id: Mapped[int] = _identity_pk()
    claim_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("claims.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    check_category: Mapped[str] = mapped_column(String(60), nullable=False)
    check_name: Mapped[str] = mapped_column(String(120), nullable=False)
    expected_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_value: Mapped[str | None] = mapped_column(Text, nullable=True)

    # All four scores/confidences kept explicitly separate
    ocr_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    classification_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    similarity_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    verification_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    verification_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="NEEDS_REVIEW"
    )
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="INFO")
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_human_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    # Relationships
    claim: Mapped["Claim"] = relationship(
        "Claim",
        back_populates="verification_results",
        overlaps="document,verification_results",
    )
    document: Mapped["Document | None"] = relationship(
        "Document",
        back_populates="verification_results",
        foreign_keys=[document_id, claim_id],
        overlaps="claim,verification_results",
    )
    reviewed_by_user: Mapped["User | None"] = relationship(
        "User",
        back_populates="reviewed_verification_results",
        foreign_keys=[reviewed_by_user_id],
    )


# ---------------------------------------------------------------------------
# 15. claim_status_history
# ---------------------------------------------------------------------------
class ClaimStatusHistory(Base):
    """Audit trail of claim status transitions and human/AI-note review events."""

    __tablename__ = "claim_status_history"
    __table_args__ = (
        Index("ix_claim_status_history_claim_created", "claim_id", "created_at"),
    )

    id: Mapped[int] = _identity_pk()
    claim_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("claims.id", ondelete="CASCADE"), nullable=False
    )
    changed_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    previous_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_ai_note: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    # Relationships
    claim: Mapped["Claim"] = relationship("Claim", back_populates="status_history")
    changed_by: Mapped["User | None"] = relationship(
        "User", back_populates="status_history_entries", foreign_keys=[changed_by_user_id]
    )


# ---------------------------------------------------------------------------
# 16. audit_logs
# ---------------------------------------------------------------------------
class AuditLog(Base):
    """
    Append-only system, RBAC, and security audit trail.

    Records actor identity, role snapshot, event type, target resource, structured
    non-secret metadata (JSONB), IP address, and timestamp.
    Never store passwords, Firebase ID tokens, API keys, or service-account secrets.
    Application DB permissions should grant INSERT and SELECT only (no UPDATE/DELETE).
    """

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_actor_created", "actor_user_id", "created_at"),
        Index("ix_audit_logs_event_created", "event_type", "created_at"),
        Index("ix_audit_logs_target", "target_type", "target_id"),
        Index("ix_audit_logs_created_at", "created_at"),
    )

    id: Mapped[int] = _identity_pk()
    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_role: Mapped[str | None] = mapped_column(String(40), nullable=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Python attr is event_metadata because 'metadata' is reserved by Declarative Base.
    event_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    # Relationships
    actor: Mapped["User | None"] = relationship(
        "User", back_populates="audit_logs", foreign_keys=[actor_user_id]
    )


# ---------------------------------------------------------------------------
# 17. system_settings
# ---------------------------------------------------------------------------
class SystemSetting(Base):
    """
    Persistent key/value configuration scoped to SYSTEM or OPERATIONAL.

    - SYSTEM      : System-level configuration managed exclusively by SUPER_ADMIN.
    - OPERATIONAL : Operational preferences managed by ADMIN and SUPER_ADMIN.
    """

    __tablename__ = "system_settings"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('SYSTEM', 'OPERATIONAL')",
            name="ck_system_settings_scope",
        ),
        Index("ix_system_settings_scope", "scope"),
    )

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default="OPERATIONAL")
    updated_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    # Relationships
    updated_by: Mapped["User | None"] = relationship(
        "User", back_populates="updated_settings", foreign_keys=[updated_by_user_id]
    )
