import { useState } from "react";
import { Link } from "react-router-dom";

function Verification() {
  const [claimId, setClaimId] = useState("");
  const [statusMessage, setStatusMessage] = useState("");

  // Replace with GET /api/claims/{claimId}/verification from FastAPI
  const checks = [];

  function handleRunCheck() {
    setStatusMessage(
      claimId.trim()
        ? `Verification trigger queued for ${claimId.trim()}. Connect POST /api/verification/run to execute OCR & policy checks.`
        : "Enter a Claim ID first to queue a verification run."
    );
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / VERIFICATION</div>
          <h1>AI &amp; Field Verification</h1>
          <p className="sub">
            Decision-support checks comparing OCR-extracted fields against policy
            and registry records.
          </p>
        </div>
        <Link className="btn" to="/documents">
          Documents
        </Link>
      </div>

      {statusMessage && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {statusMessage}
        </div>
      )}

      <div className="toolbar">
        <input
          className="field"
          placeholder="Enter Claim ID (e.g. CLM-2026-00125)..."
          value={claimId}
          onChange={(e) => setClaimId(e.target.value)}
        />
        <button type="button" className="btn primary" onClick={handleRunCheck}>
          Run Verification
        </button>
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Field / Check</th>
                <th>Policy / Registry</th>
                <th>Extracted (OCR)</th>
                <th>Confidence</th>
                <th>Outcome</th>
              </tr>
            </thead>
            <tbody>
              {checks.length === 0 ? (
                <tr>
                  <td colSpan={5} className="muted">
                    No verification results loaded yet.
                  </td>
                </tr>
              ) : (
                checks.map((row) => (
                  <tr key={row.id}>
                    <td>{row.field}</td>
                    <td>{row.expected}</td>
                    <td>{row.actual}</td>
                    <td>{row.confidence ?? "—"}</td>
                    <td>{row.outcome}</td>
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

export default Verification;