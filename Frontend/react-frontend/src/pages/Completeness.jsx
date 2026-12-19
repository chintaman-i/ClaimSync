import { useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api";

function Completeness() {
  const [claimId, setClaimId] = useState("");
  const [summary, setSummary] = useState({
    score: 0,
    requiredCount: 0,
    uploadedCount: 0,
    missingCount: 0,
  });
  const [checklist, setChecklist] = useState([]);
  const [error, setError] = useState("");

  async function handleCheck() {
    setError("");
    if (!claimId.trim()) {
      setError("Enter a Claim ID first.");
      return;
    }
    try {
      const data = await apiFetch(
        `/api/claims/${encodeURIComponent(claimId.trim())}/completeness`
      );
      setSummary({
        score: data.score,
        requiredCount: data.requiredCount,
        uploadedCount: data.uploadedCount,
        missingCount: data.missingCount,
      });
      setChecklist(data.checklist || []);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / COMPLETENESS</div>
          <h1>Document Completeness</h1>
          <p className="sub">
            Verify required claim documents and flag missing items before
            reviewer sign-off.
          </p>
        </div>
        <Link className="btn" to="/documents">
          Back to Documents
        </Link>
      </div>

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}

      <div className="toolbar">
        <input
          className="field"
          placeholder="Enter Claim ID (e.g. CLM-2026-00001)..."
          value={claimId}
          onChange={(e) => setClaimId(e.target.value)}
        />
        <button type="button" className="btn primary" onClick={handleCheck}>
          Check Completeness
        </button>
      </div>

      <div className="grid stats">
        <div className="stat">
          <div className="label">Completeness Score</div>
          <div className="value">{summary.score}%</div>
          <div className="note">Based on mandatory checklist</div>
        </div>
        <div className="stat">
          <div className="label">Required Docs</div>
          <div className="value">{summary.requiredCount}</div>
          <div className="note">Policy checklist</div>
        </div>
        <div className="stat">
          <div className="label">Uploaded</div>
          <div className="value">{summary.uploadedCount}</div>
          <div className="note">Received files</div>
        </div>
        <div className="stat">
          <div className="label">Missing</div>
          <div className="value">{summary.missingCount}</div>
          <div className="note">Follow-up required</div>
        </div>
      </div>

      <section className="panel">
        <h2>Required Checklist</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Document Type</th>
                <th>Mandatory</th>
                <th>Status</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>
              {checklist.length === 0 ? (
                <tr>
                  <td colSpan={4} className="muted">
                    Enter a Claim ID and click Check Completeness.
                  </td>
                </tr>
              ) : (
                checklist.map((item) => (
                  <tr key={item.id}>
                    <td>{item.name}</td>
                    <td>{item.mandatory ? "Yes" : "No"}</td>
                    <td>{item.status}</td>
                    <td>{item.notes || "—"}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

export default Completeness;
