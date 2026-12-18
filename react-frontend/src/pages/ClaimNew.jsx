import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

const STEPS = [
  "01 · Policy",
  "02 · Claim Type",
  "03 · Incident",
  "04 · Nominee",
  "05 · Documents",
  "06 · Review",
];

const INITIAL_FORM = {
  policyNumber: "",
  policyholderName: "",
  policyType: "Whole Life Plan",
  policyStatus: "Active",
  claimType: "Death Claim",
  incidentDate: "",
  claimAmount: "",
  description: "",
  nomineeName: "",
  nomineeRelation: "Spouse",
  nomineePhone: "",
  notes: "",
};

function ClaimNew() {
  const navigate = useNavigate();
  const [stepIndex, setStepIndex] = useState(0);
  const [form, setForm] = useState(INITIAL_FORM);
  const [submittedMessage, setSubmittedMessage] = useState("");

  function updateField(field, value) {
    setSubmittedMessage("");
    setForm((prev) => ({ ...prev, [field]: value }));
  }

  function handleNext() {
    setStepIndex((prev) => Math.min(prev + 1, STEPS.length - 1));
  }

  function handleBack() {
    setStepIndex((prev) => Math.max(prev - 1, 0));
  }

  function handleSubmit(e) {
    e.preventDefault();
    setSubmittedMessage(
      "Draft captured locally. Connect POST /api/claims to persist this claim to PostgreSQL."
    );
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
              <input
                id="policyNumber"
                placeholder="e.g. LIC-PL-784521"
                value={form.policyNumber}
                onChange={(e) => updateField("policyNumber", e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="policyholderName">Policyholder Name</label>
              <input
                id="policyholderName"
                placeholder="Full name"
                value={form.policyholderName}
                onChange={(e) =>
                  updateField("policyholderName", e.target.value)
                }
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="policyType">Policy Type</label>
              <select
                id="policyType"
                value={form.policyType}
                onChange={(e) => updateField("policyType", e.target.value)}
              >
                <option>Whole Life Plan</option>
                <option>Term Life Plan</option>
                <option>Endowment Plan</option>
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="policyStatus">Policy Status</label>
              <input
                id="policyStatus"
                value={form.policyStatus}
                onChange={(e) => updateField("policyStatus", e.target.value)}
              />
            </div>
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
              <label htmlFor="claimAmount">Claim Amount</label>
              <input
                id="claimAmount"
                type="number"
                min="1"
                step="0.01"
                placeholder="e.g. 500000"
                value={form.claimAmount}
                onChange={(e) => updateField("claimAmount", e.target.value)}
                required
              />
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
            <div className="form-group">
              <label htmlFor="nomineeName">Nominee / Claimant Name</label>
              <input
                id="nomineeName"
                placeholder="Full name"
                value={form.nomineeName}
                onChange={(e) => updateField("nomineeName", e.target.value)}
              />
            </div>
            <div className="form-group">
              <label htmlFor="nomineeRelation">Relationship</label>
              <select
                id="nomineeRelation"
                value={form.nomineeRelation}
                onChange={(e) => updateField("nomineeRelation", e.target.value)}
              >
                <option>Spouse</option>
                <option>Child</option>
                <option>Parent</option>
                <option>Other</option>
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="nomineePhone">Contact Phone</label>
              <input
                id="nomineePhone"
                placeholder="Phone number"
                value={form.nomineePhone}
                onChange={(e) => updateField("nomineePhone", e.target.value)}
              />
            </div>
          </div>
        )}

        {stepIndex === 4 && (
          <div className="notice info">
            Document checklist &amp; uploads will connect to the Documents/OCR
            endpoints next. Add any intake notes below.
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
                  <th>Claim Type</th>
                  <td>{form.claimType}</td>
                </tr>
                <tr>
                  <th>Claim Amount</th>
                  <td>{form.claimAmount || "—"}</td>
                </tr>
                <tr>
                  <th>Incident Date</th>
                  <td>{form.incidentDate || "—"}</td>
                </tr>
                <tr>
                  <th>Nominee</th>
                  <td>
                    {form.nomineeName || "—"} ({form.nomineeRelation})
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
                <button type="submit" className="btn primary">
                  Save Draft
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => navigate("/claims")}
                >
                  Done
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