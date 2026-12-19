import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

const STEPS = [
  "01 · Policy",
  "02 · Claim Type",
  "03 · Incident",
  "04 · Nominee",
  "05 · Documents",
  "06 · Review",
];

const CLAIM_TYPE_MAP = {
  "Death Claim": "DEATH",
  "Maturity Claim": "MATURITY",
  "Critical Illness": "CRITICAL_ILLNESS",
};

const INITIAL_FORM = {
  policyNumber: "",
  policyholderName: "",
  policyType: "",
  policyStatus: "",
  sumAssured: "",
  claimType: "Death Claim",
  incidentDate: "",
  claimAmount: "",
  description: "",
  nomineeId: "",
  nomineeName: "",
  nomineeRelation: "",
  nomineePhone: "",
  notes: "",
};

function ClaimNew() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const isStaff = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"].includes(user?.roleCode);
  const [stepIndex, setStepIndex] = useState(0);
  const [form, setForm] = useState(INITIAL_FORM);
  const [accessiblePolicies, setAccessiblePolicies] = useState([]);
  const [verifiedPolicy, setVerifiedPolicy] = useState(null);
  const [policyNominees, setPolicyNominees] = useState([]);
  const [nomineesLoaded, setNomineesLoaded] = useState(false);
  const [nomineeError, setNomineeError] = useState("");
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupError, setLookupError] = useState("");
  const [submittedMessage, setSubmittedMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const lookupRequestIdRef = useRef(0);

  useEffect(() => {
    let active = true;
    apiFetch("/api/policies")
      .then((rows) => {
        if (active && Array.isArray(rows)) {
          setAccessiblePolicies(rows);
        }
      })
      .catch(() => {
        // Non-blocking: manual Verify Policy lookup still surfaces exact errors
      });
    return () => {
      active = false;
    };
  }, []);

  const ownNominees = policyNominees.filter(
    (n) => user?.id != null && n.user_id === user.id
  );
  const hasMultipleOwnNominees = !isStaff && ownNominees.length > 1;
  const selectableNominees = isStaff
    ? policyNominees
    : ownNominees.length > 0
      ? ownNominees
      : policyNominees;

  const applySelectedNominee = useCallback((nominee) => {
    if (!nominee) {
      setForm((prev) => ({
        ...prev,
        nomineeId: "",
        nomineeName: "",
        nomineeRelation: "",
        nomineePhone: "",
      }));
      return;
    }
    setForm((prev) => ({
      ...prev,
      nomineeId: String(nominee.id),
      nomineeName: nominee.full_name || "",
      nomineeRelation: nominee.relationship_to_insured || "",
      nomineePhone: nominee.phone || "",
    }));
  }, []);

  const applyVerifiedPolicy = useCallback((policy, nominees = [], nomErr = "") => {
    const isNewPolicy = !verifiedPolicy || verifiedPolicy.id !== policy.id;
    setVerifiedPolicy(policy);
    setLookupError("");
    setPolicyNominees(nominees);
    setNomineesLoaded(true);
    setNomineeError(nomErr);

    const matchingOwn = nominees.filter(
      (n) => user?.id != null && n.user_id === user.id
    );
    // Auto-select ONLY when exactly one nominee record belongs to the authenticated claimant.
    // Never silently select the first nominee when multiple records exist.
    const autoNominee =
      !isStaff && matchingOwn.length === 1 ? matchingOwn[0] : null;

    setForm((prev) => ({
      ...prev,
      policyNumber: policy.policy_number || prev.policyNumber,
      policyholderName: policy.policyholder_name || "",
      policyType: policy.policy_type || "",
      policyStatus: policy.status || "",
      sumAssured: policy.sum_assured != null ? String(policy.sum_assured) : "",
      claimAmount:
        isNewPolicy && policy.sum_assured != null
          ? String(policy.sum_assured)
          : prev.claimAmount,
      nomineeId: autoNominee ? String(autoNominee.id) : "",
      nomineeName: autoNominee ? autoNominee.full_name || "" : "",
      nomineeRelation: autoNominee ? autoNominee.relationship_to_insured || "" : "",
      nomineePhone: autoNominee ? autoNominee.phone || "" : "",
    }));
  }, [verifiedPolicy, user?.id, isStaff]);

  const clearVerifiedPolicy = useCallback(() => {
    setVerifiedPolicy(null);
    setPolicyNominees([]);
    setNomineesLoaded(false);
    setNomineeError("");
    setForm((prev) => ({
      ...prev,
      policyholderName: "",
      policyType: "",
      policyStatus: "",
      sumAssured: "",
      claimAmount: "",
      nomineeId: "",
      nomineeName: "",
      nomineeRelation: "",
      nomineePhone: "",
    }));
  }, []);

  const lookupPolicy = useCallback(
    async (rawPolicyNumber) => {
      const trimmed = (rawPolicyNumber ?? form.policyNumber).trim();
      if (!trimmed) {
        clearVerifiedPolicy();
        setLookupError("Enter a policy number to verify.");
        return;
      }

      const requestId = ++lookupRequestIdRef.current;
      setLookupLoading(true);
      setLookupError("");
      setNomineeError("");
      setErrorMessage("");
      try {
        const policy = await apiFetch(
          `/api/policies/${encodeURIComponent(trimmed)}`
        );
        if (requestId !== lookupRequestIdRef.current) return;

        let nominees = [];
        let nomErr = "";
        try {
          const rows = await apiFetch(`/api/policies/${policy.id}/nominees`);
          if (Array.isArray(rows)) nominees = rows;
        } catch (err) {
          nomErr = err.message || "Could not load nominee records for this policy.";
        }
        if (requestId !== lookupRequestIdRef.current) return;
        applyVerifiedPolicy(policy, nominees, nomErr);
      } catch (err) {
        if (requestId !== lookupRequestIdRef.current) return;
        clearVerifiedPolicy();
        setLookupError(err.message || "Policy lookup failed.");
      } finally {
        if (requestId === lookupRequestIdRef.current) {
          setLookupLoading(false);
        }
      }
    },
    [form.policyNumber, applyVerifiedPolicy, clearVerifiedPolicy]
  );

  // Auto-populate when the typed value matches an accessible policy number
  useEffect(() => {
    const trimmed = form.policyNumber.trim();
    if (!trimmed) return;
    if (
      verifiedPolicy &&
      verifiedPolicy.policy_number.toLowerCase() === trimmed.toLowerCase()
    ) {
      return;
    }
    const matched = accessiblePolicies.find(
      (p) => p.policy_number?.toLowerCase() === trimmed.toLowerCase()
    );
    if (!matched) return;

    const timer = setTimeout(() => {
      lookupPolicy(matched.policy_number);
    }, 300);
    return () => clearTimeout(timer);
  }, [form.policyNumber, accessiblePolicies, verifiedPolicy, lookupPolicy]);

  function updateField(field, value) {
    setSubmittedMessage("");
    setErrorMessage("");
    if (field === "policyNumber") {
      setLookupError("");
      const trimmed = value.trim();
      const stillMatchesVerified =
        verifiedPolicy &&
        verifiedPolicy.policy_number.toLowerCase() === trimmed.toLowerCase();
      setForm((prev) => ({
        ...prev,
        policyNumber: value,
        ...(stillMatchesVerified
          ? {}
          : {
              policyholderName: "",
              policyType: "",
              policyStatus: "",
              sumAssured: "",
              claimAmount: "",
              nomineeId: "",
              nomineeName: "",
              nomineeRelation: "",
              nomineePhone: "",
            }),
      }));
      if (!stillMatchesVerified) {
        setVerifiedPolicy(null);
        setPolicyNominees([]);
        setNomineesLoaded(false);
        setNomineeError("");
      }
      return;
    }
    setForm((prev) => ({ ...prev, [field]: value }));
  }

  function handleNext() {
    setStepIndex((prev) => Math.min(prev + 1, STEPS.length - 1));
  }

  function handleBack() {
    setStepIndex((prev) => Math.max(prev - 1, 0));
  }

  const numericAmount = Number(form.claimAmount);
  const numericSumAssured = verifiedPolicy ? Number(verifiedPolicy.sum_assured) : null;
  const amountValidationError =
    form.claimAmount && (!Number.isFinite(numericAmount) || numericAmount <= 0)
      ? "Requested claim amount must be greater than zero."
      : form.claimAmount &&
          numericSumAssured != null &&
          numericAmount > numericSumAssured
        ? `Requested claim amount (${form.claimAmount}) exceeds policy sum assured (${verifiedPolicy.sum_assured}).`
        : "";

  async function saveClaim(submitImmediately) {
    setErrorMessage("");
    setSubmittedMessage("");
    if (!form.policyNumber.trim() || !form.claimAmount) {
      setErrorMessage("Policy Number and Claim Amount are required.");
      return;
    }
    if (amountValidationError) {
      setErrorMessage(amountValidationError);
      return;
    }
    if (hasMultipleOwnNominees && !form.nomineeId) {
      setErrorMessage(
        "Multiple nominee records are linked to your account for this policy. Please select one in Step 04 · Nominee."
      );
      setStepIndex(3);
      return;
    }
    setSaving(true);
    try {
      const created = await apiFetch("/api/claims", {
        method: "POST",
        body: JSON.stringify({
          policy_id: verifiedPolicy?.id || null,
          policy_number: form.policyNumber.trim(),
          nominee_id: form.nomineeId ? Number(form.nomineeId) : null,
          claim_type_code: CLAIM_TYPE_MAP[form.claimType] || "DEATH",
          incident_date: form.incidentDate || null,
          claim_amount: numericAmount,
          description: form.description || null,
          intake_notes: form.notes || null,
          submit_immediately: submitImmediately,
        }),
      });
      setSubmittedMessage(
        `Claim ${created.claim_number} saved with status ${created.status}.`
      );
      navigate(`/claims/${created.claim_number}`);
    } catch (err) {
      setErrorMessage(err.message);
    } finally {
      setSaving(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    saveClaim(false);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / NEW CLAIM</div>
          <h1>Register New Claim</h1>
          <p className="sub">
            Verify policy details, capture claim particulars, and review before
            submission.
          </p>
        </div>
        <Link className="btn" to="/claims">
          Back to Claims
        </Link>
      </div>

      <div className="stepper" style={{ marginBottom: 16 }}>
        {STEPS.map((label, idx) => (
          <button
            key={label}
            type="button"
            className={`step ${idx === stepIndex ? "active" : ""}`}
            onClick={() => setStepIndex(idx)}
          >
            {label}
          </button>
        ))}
      </div>

      {errorMessage && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {errorMessage}
        </div>
      )}
      {submittedMessage && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {submittedMessage}
        </div>
      )}

      <form className="panel" onSubmit={handleSubmit}>
        {stepIndex === 0 && (
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="policyNumber">Policy Number</label>
              <div style={{ display: "flex", gap: 8 }}>
                <input
                  id="policyNumber"
                  list="accessible-policies-list"
                  placeholder="e.g. LIC-DEMO-2026-001"
                  value={form.policyNumber}
                  onChange={(e) => updateField("policyNumber", e.target.value)}
                  onBlur={() => {
                    const trimmed = form.policyNumber.trim();
                    const alreadyVerified =
                      verifiedPolicy &&
                      verifiedPolicy.policy_number.toLowerCase() ===
                        trimmed.toLowerCase();
                    if (trimmed && !alreadyVerified && !lookupLoading) {
                      lookupPolicy(trimmed);
                    }
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      lookupPolicy(form.policyNumber);
                    }
                  }}
                  required
                />
                <button
                  type="button"
                  className="btn"
                  style={{ whiteSpace: "nowrap" }}
                  disabled={lookupLoading}
                  onClick={() => lookupPolicy(form.policyNumber)}
                >
                  {lookupLoading ? "Checking..." : "Verify Policy"}
                </button>
              </div>
              <datalist id="accessible-policies-list">
                {accessiblePolicies.map((p) => (
                  <option key={p.id} value={p.policy_number}>
                    {p.policyholder_name
                      ? `${p.policyholder_name} · ${p.policy_type}`
                      : p.plan_name}
                  </option>
                ))}
              </datalist>
            </div>
            <div className="form-group">
              <label htmlFor="policyholderName">Policyholder Name</label>
              <input
                id="policyholderName"
                placeholder="Full name (verified against DB)"
                value={form.policyholderName}
                readOnly
              />
            </div>
            <div className="form-group">
              <label htmlFor="policyType">Policy Type</label>
              <input
                id="policyType"
                placeholder="Verified policy type"
                value={form.policyType}
                readOnly
              />
            </div>
            <div className="form-group">
              <label htmlFor="policyStatus">Policy Status</label>
              <input
                id="policyStatus"
                placeholder="Verified policy status"
                value={form.policyStatus}
                readOnly
              />
            </div>
            <div className="form-group">
              <label htmlFor="sumAssured">Sum Assured</label>
              <input
                id="sumAssured"
                placeholder="Verified policy sum assured"
                value={form.sumAssured}
                readOnly
              />
            </div>
            {lookupError && (
              <div className="notice" style={{ gridColumn: "1 / -1" }}>
                {lookupError}
              </div>
            )}
            {verifiedPolicy && (
              <div className="notice info" style={{ gridColumn: "1 / -1" }}>
                Policy verified: <strong>{verifiedPolicy.policy_number}</strong>{" "}
                — {verifiedPolicy.plan_name} ({verifiedPolicy.policy_type}) ·
                Status: <strong>{verifiedPolicy.status}</strong> · Sum Assured:{" "}
                <strong>{verifiedPolicy.sum_assured}</strong>
              </div>
            )}
          </div>
        )}

        {stepIndex === 1 && (
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="claimType">Claim Type</label>
              <select
                id="claimType"
                value={form.claimType}
                onChange={(e) => updateField("claimType", e.target.value)}
              >
                <option>Death Claim</option>
                <option>Maturity Claim</option>
                <option>Critical Illness</option>
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="claimAmount">Requested Claim Amount</label>
              <input
                id="claimAmount"
                type="number"
                min="1"
                max={numericSumAssured ?? undefined}
                step="0.01"
                placeholder={
                  form.sumAssured
                    ? `Up to ${form.sumAssured}`
                    : "Verify policy first"
                }
                value={form.claimAmount}
                onChange={(e) => updateField("claimAmount", e.target.value)}
                required
              />
            </div>
            <div className="form-group full">
              {amountValidationError ? (
                <div className="notice">{amountValidationError}</div>
              ) : verifiedPolicy ? (
                <div className="notice info">
                  Policy coverage (Sum Assured):{" "}
                  <strong>{verifiedPolicy.sum_assured}</strong>. Pre-filled as
                  the initial requested amount; you may edit it if needed. Final
                  payable settlement is determined by an authorized human
                  reviewer and may differ from the sum assured.
                </div>
              ) : (
                <div className="notice info">
                  Verify a policy in Step 01 to load its sum assured coverage
                  limit before submitting.
                </div>
              )}
            </div>
          </div>
        )}

        {stepIndex === 2 && (
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="incidentDate">Incident / Event Date</label>
              <input
                id="incidentDate"
                type="date"
                value={form.incidentDate}
                onChange={(e) => updateField("incidentDate", e.target.value)}
              />
            </div>
            <div className="form-group full">
              <label htmlFor="description">Incident Description</label>
              <textarea
                id="description"
                rows={4}
                placeholder="Summarize the event and supporting context..."
                value={form.description}
                onChange={(e) => updateField("description", e.target.value)}
              />
            </div>
          </div>
        )}

        {stepIndex === 3 && (
          <div className="form-grid">
            {!verifiedPolicy && (
              <div className="notice" style={{ gridColumn: "1 / -1" }}>
                Verify a policy in Step 01 first to fetch authorized nominee
                information from PostgreSQL.
              </div>
            )}
            {verifiedPolicy && nomineeError && (
              <div className="notice" style={{ gridColumn: "1 / -1" }}>
                {nomineeError}
              </div>
            )}
            {verifiedPolicy &&
              nomineesLoaded &&
              !nomineeError &&
              selectableNominees.length === 0 && (
                <div className="notice" style={{ gridColumn: "1 / -1" }}>
                  No nominee record is registered or linked to your account for
                  policy <strong>{verifiedPolicy.policy_number}</strong>. Please
                  contact an administrator if nominee details should be added.
                </div>
              )}
            {verifiedPolicy &&
              (hasMultipleOwnNominees ||
                (selectableNominees.length > 0 &&
                  (isStaff || ownNominees.length === 0))) && (
                <div className="form-group full">
                  <label htmlFor="nomineeSelect">
                    {hasMultipleOwnNominees
                      ? "Select Your Nominee Record (Required)"
                      : "Select Eligible Nominee"}
                  </label>
                  <select
                    id="nomineeSelect"
                    value={form.nomineeId}
                    onChange={(e) => {
                      const chosen = selectableNominees.find(
                        (n) => String(n.id) === e.target.value
                      );
                      applySelectedNominee(chosen || null);
                    }}
                  >
                    <option value="">— Select nominee record —</option>
                    {selectableNominees.map((n) => (
                      <option key={n.id} value={n.id}>
                        {n.full_name} · {n.relationship_to_insured} (
                        {n.share_percentage}% share)
                      </option>
                    ))}
                  </select>
                </div>
              )}
            <div className="form-group">
              <label htmlFor="nomineeName">Nominee / Claimant Name</label>
              <input
                id="nomineeName"
                placeholder="Fetched from PostgreSQL"
                value={form.nomineeName}
                readOnly
              />
            </div>
            <div className="form-group">
              <label htmlFor="nomineeRelation">Relationship</label>
              <input
                id="nomineeRelation"
                placeholder="Fetched from PostgreSQL"
                value={form.nomineeRelation}
                readOnly
              />
            </div>
            <div className="form-group">
              <label htmlFor="nomineePhone">Registered Contact Phone</label>
              <input
                id="nomineePhone"
                placeholder={
                  form.nomineeId
                    ? "Not provided on record"
                    : "Fetched from PostgreSQL"
                }
                value={form.nomineePhone}
                readOnly
              />
            </div>
            {verifiedPolicy && form.nomineeId && (
              <div className="notice info" style={{ gridColumn: "1 / -1" }}>
                Nominee details are verified read-only from PostgreSQL. The
                backend re-verifies nominee eligibility and policy ownership on
                submission.
              </div>
            )}
          </div>
        )}

        {stepIndex === 4 && (
          <div className="notice info">
            Save or submit the claim first, then upload PDF/JPG/PNG supporting
            documents from the Documents page. Add any intake notes below.
            <div className="form-group full" style={{ marginTop: 12 }}>
              <label htmlFor="notes">Intake Notes</label>
              <textarea
                id="notes"
                rows={3}
                value={form.notes}
                onChange={(e) => updateField("notes", e.target.value)}
              />
            </div>
          </div>
        )}

        {stepIndex === 5 && (
          <div className="table-wrap">
            <table>
              <tbody>
                <tr>
                  <th>Policy Number</th>
                  <td>{form.policyNumber || "—"}</td>
                </tr>
                <tr>
                  <th>Policyholder</th>
                  <td>{form.policyholderName || "—"}</td>
                </tr>
                <tr>
                  <th>Policy Type</th>
                  <td>{form.policyType || "—"}</td>
                </tr>
                <tr>
                  <th>Policy Status</th>
                  <td>{form.policyStatus || "—"}</td>
                </tr>
                <tr>
                  <th>Sum Assured</th>
                  <td>{form.sumAssured || "—"}</td>
                </tr>
                <tr>
                  <th>Claim Type</th>
                  <td>{form.claimType}</td>
                </tr>
                <tr>
                  <th>Requested Claim Amount</th>
                  <td>{form.claimAmount || "—"}</td>
                </tr>
                <tr>
                  <th>Incident Date</th>
                  <td>{form.incidentDate || "—"}</td>
                </tr>
                <tr>
                  <th>Nominee</th>
                  <td>
                    {form.nomineeName
                      ? `${form.nomineeName}${
                          form.nomineeRelation ? ` (${form.nomineeRelation})` : ""
                        }${form.nomineePhone ? ` · ${form.nomineePhone}` : ""}`
                      : "—"}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        )}

        <div
          className="page-head"
          style={{ marginTop: 20, marginBottom: 0 }}
        >
          <button
            type="button"
            className="btn"
            disabled={stepIndex === 0}
            onClick={handleBack}
          >
            Previous
          </button>

          <div style={{ display: "flex", gap: 8 }}>
            {stepIndex < STEPS.length - 1 ? (
              <button type="button" className="btn primary" onClick={handleNext}>
                Next Step
              </button>
            ) : (
              <>
                <button type="submit" className="btn" disabled={saving}>
                  Save Draft
                </button>
                <button
                  type="button"
                  className="btn primary"
                  disabled={saving}
                  onClick={() => saveClaim(true)}
                >
                  {saving ? "Saving..." : "Submit Claim"}
                </button>
              </>
            )}
          </div>
        </div>
      </form>
    </>
  );
}

export default ClaimNew;
