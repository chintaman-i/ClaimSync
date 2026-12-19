import { useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api";

function Verification() {
  const [claimId, setClaimId] = useState("");
  const [statusMessage, setStatusMessage] = useState("");
  const [error, setError] = useState("");
  const [checks, setChecks] = useState([]);
  const [running, setRunning] = useState(false);

  async function handleRunCheck() {
    setError("");
    setStatusMessage("");
    if (!claimId.trim()) {
      setError("Enter a Claim ID first to run verification.");
      return;
    }
    setRunning(true);
    try {
      const res = await apiFetch("/api/verification/run", {
        method: "POST",
        body: JSON.stringify({ claim_id: claimId.trim() }),
      });
      setChecks(res.results || []);
      setStatusMessage(
        `Executed ${res.checks_count} decision-support check(s) for ${res.claim_number}. ` +
          (res.note || "")
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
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

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}
      {statusMessage && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {statusMessage}
        </div>
      )}

      <div className="toolbar">
        <input
          className="field"
          placeholder="Enter Claim ID (e.g. CLM-2026-00001)..."
          value={claimId}
          onChange={(e) => setClaimId(e.target.value)}
        />
        <button
          type="button"
          className="btn primary"
          disabled={running}
          onClick={handleRunCheck}
        >
          {running ? "Running..." : "Run Verification"}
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
                <th>OCR / Cls / Sim / Ver</th>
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
                    <td>{row.check_name}</td>
                    <td>{row.expected_value || "—"}</td>
                    <td>{row.extracted_value || "—"}</td>
                    <td>
                      {row.ocr_confidence ?? "—"} / {row.classification_confidence ?? "—"} /{" "}
                      {row.similarity_score ?? "—"} / {row.verification_confidence ?? "—"}
                    </td>
                    <td>{row.verification_status}</td>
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
