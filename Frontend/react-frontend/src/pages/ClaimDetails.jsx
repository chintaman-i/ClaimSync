import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiDownloadFile, apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

const TABS = ["Overview", "Documents", "Verification", "Audit History"];

function ClaimDetails() {
  const { claimId } = useParams();
  const { user } = useAuth();
  const activeClaimId = claimId || "";

  const [activeTab, setActiveTab] = useState("Overview");
  const [reviewNote, setReviewNote] = useState("");
  const [statusMessage, setStatusMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const [claimData, setClaimData] = useState(null);
  const [staffList, setStaffList] = useState([]);
  const [selectedOfficer, setSelectedOfficer] = useState("");

  const isStaff = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"].includes(user?.roleCode);
  const canDecide = ["ADMIN", "CLAIMS_OFFICER"].includes(user?.roleCode);

  const loadClaim = useCallback(async () => {
    if (!activeClaimId) return;
    setErrorMessage("");
    try {
      const data = await apiFetch(`/api/claims/${encodeURIComponent(activeClaimId)}`);
      setClaimData(data);
      setSelectedOfficer(data.assigned_officer_id ? String(data.assigned_officer_id) : "");
      if (isStaff) {
        try {
          const staff = await apiFetch("/api/admin/staff");
          setStaffList(staff);
        } catch {
          // Ignore silently if role cannot list staff
        }
      }
    } catch (err) {
      setErrorMessage(err.message);
    }
  }, [activeClaimId, isStaff]);

  useEffect(() => {
    loadClaim();
  }, [loadClaim]);

  const claim = claimData
    ? {
        id: claimData.id,
        claimId: claimData.claim_number,
        policyNumber: claimData.policy_number || "—",
        policyholder: claimData.policyholder_name || "—",
        claimType: claimData.claim_type_name || "—",
        submittedDate: claimData.submitted_at ? claimData.submitted_at.slice(0, 10) : "Draft",
        status: claimData.status,
        completeness: `${Number(claimData.completeness_score || 0).toFixed(0)}%`,
        assignedOfficer: claimData.assigned_officer_name || "Unassigned",
        amount: claimData.claim_amount,
      }
    : {
        claimId: activeClaimId,
        policyNumber: "—",
        policyholder: "—",
        claimType: "—",
        submittedDate: "—",
        status: "Loading...",
        completeness: "0%",
        assignedOfficer: "Unassigned",
        amount: "—",
      };

  const documents = claimData?.documents || [];
  const verificationChecks = claimData?.verification_results || [];
  const history = claimData?.status_history || [];

  async function handleStatusUpdate(newStatus) {
    setErrorMessage("");
    setStatusMessage("");
    try {
      await apiFetch(`/api/claims/${encodeURIComponent(activeClaimId)}/status`, {
        method: "PATCH",
        body: JSON.stringify({
          status: newStatus,
          remarks: reviewNote || null,
          decision_reason: reviewNote || null,
        }),
      });
      setStatusMessage(`Claim status updated to ${newStatus}.`);
      setReviewNote("");
      await loadClaim();
    } catch (err) {
      setErrorMessage(err.message);
    }
  }

  async function handleAssignOfficer() {
    setErrorMessage("");
    setStatusMessage("");
    try {
      await apiFetch(`/api/admin/claims/${encodeURIComponent(activeClaimId)}/assign`, {
        method: "PATCH",
        body: JSON.stringify({
          assigned_officer_id: selectedOfficer ? Number(selectedOfficer) : null,
          remarks: reviewNote || null,
        }),
      });
      setStatusMessage("Claim officer assignment updated.");
      await loadClaim();
    } catch (err) {
      setErrorMessage(err.message);
    }
  }

  async function handleMarkReviewed(resultId) {
    setErrorMessage("");
    try {
      await apiFetch(`/api/verification/results/${resultId}/review`, { method: "PATCH" });
      await loadClaim();
    } catch (err) {
      setErrorMessage(err.message);
    }
  }

  async function handleSubmitDraft() {
    if (!claimData?.id) return;
    setErrorMessage("");
    setStatusMessage("");
    try {
      await apiFetch(`/api/claims/${claimData.id}/submit`, { method: "POST" });
      setStatusMessage("Draft claim submitted for review.");
      await loadClaim();
    } catch (err) {
      setErrorMessage(err.message);
    }
  }

  async function handleRunVerification() {
    setErrorMessage("");
    setStatusMessage("");
    try {
      const res = await apiFetch("/api/verification/run", {
        method: "POST",
        body: JSON.stringify({ claim_id: activeClaimId }),
      });
      setStatusMessage(
        `Verification completed (${res.checks_count} checks). Human review required for final decision.`
      );
      await loadClaim();
    } catch (err) {
      setErrorMessage(err.message);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / CLAIM DETAILS</div>
          <h1>{claim.claimId}</h1>
          <p className="sub">
            Decision-support view. Final approval or rejection remains with
            authorized personnel.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <Link className="btn" to="/claims">
            Back to Claims
          </Link>
          <Link className="btn" to="/documents">
            Documents
          </Link>
        </div>
      </div>

      {errorMessage && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {errorMessage}
        </div>
      )}
      {statusMessage && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {statusMessage}
        </div>
      )}

      <div className="tabs" style={{ marginBottom: 16 }}>
        {TABS.map((tab) => (
          <button
            key={tab}
            type="button"
            className={`tab ${activeTab === tab ? "active" : ""}`}
            onClick={() => setActiveTab(tab)}
          >
            {tab}
          </button>
        ))}
      </div>

      {activeTab === "Overview" && (
        <div className="grid two-col">
          <section className="panel">
            <h2>Claim Summary</h2>
            <div className="table-wrap">
              <table>
                <tbody>
                  <tr>
                    <th>Claim ID</th>
                    <td>{claim.claimId}</td>
                  </tr>
                  <tr>
                    <th>Policy Number</th>
                    <td>{claim.policyNumber}</td>
                  </tr>
                  <tr>
                    <th>Policyholder</th>
                    <td>{claim.policyholder}</td>
                  </tr>
                  <tr>
                    <th>Claim Type</th>
                    <td>{claim.claimType}</td>
                  </tr>
                  <tr>
                    <th>Claim Amount</th>
                    <td>{claim.amount}</td>
                  </tr>
                  <tr>
                    <th>Submitted</th>
                    <td>{claim.submittedDate}</td>
                  </tr>
                  <tr>
                    <th>Assigned Officer</th>
                    <td>{claim.assignedOfficer}</td>
                  </tr>
                  <tr>
                    <th>Completeness</th>
                    <td>{claim.completeness}</td>
                  </tr>
                  <tr>
                    <th>Status</th>
                    <td>
                      <span className="badge blue">{claim.status}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            {claim.status === "DRAFT" && (
              <div style={{ marginTop: 12 }}>
                <button type="button" className="btn primary" onClick={handleSubmitDraft}>
                  Submit Draft Claim
                </button>
              </div>
            )}
          </section>

          <section className="panel">
            <h2>Reviewer Decision Notes</h2>
            {canDecide && staffList.length > 0 && (
              <div className="form-group" style={{ marginBottom: 12 }}>
                <label htmlFor="assignOfficer">Assign Officer</label>
                <div style={{ display: "flex", gap: 8 }}>
                  <select
                    id="assignOfficer"
                    className="select"
                    value={selectedOfficer}
                    onChange={(e) => setSelectedOfficer(e.target.value)}
                  >
                    <option value="">Unassigned</option>
                    {staffList.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.full_name} ({s.role_code})
                      </option>
                    ))}
                  </select>
                  <button type="button" className="btn" onClick={handleAssignOfficer}>
                    Assign
                  </button>
                </div>
              </div>
            )}
            <div className="form-group">
              <label htmlFor="reviewNote">Internal Note / Decision Reason</label>
              <textarea
                id="reviewNote"
                rows={4}
                placeholder="Add verification notes or decision reason..."
                value={reviewNote}
                onChange={(e) => setReviewNote(e.target.value)}
              />
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {isStaff && (
                <>
                  <button
                    type="button"
                    className="btn primary"
                    onClick={() => handleStatusUpdate("UNDER_REVIEW")}
                  >
                    Mark Under Review
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => handleStatusUpdate("PENDING_DOCUMENTS")}
                  >
                    Request Documents
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => handleStatusUpdate("ADDITIONAL_INFO_REQUIRED")}
                  >
                    Request Info
                  </button>
                  <button type="button" className="btn" onClick={handleRunVerification}>
                    Run Verification
                  </button>
                </>
              )}
              {canDecide && (
                <>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => handleStatusUpdate("APPROVED")}
                  >
                    Approve (Human)
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => handleStatusUpdate("REJECTED")}
                  >
                    Reject (Human)
                  </button>
                </>
              )}
              {!isStaff && (
                <p className="small muted">
                  Status updates and final decisions are performed by authorized claims officers.
                </p>
              )}
            </div>
          </section>
        </div>
      )}

      {activeTab === "Documents" && (
        <section className="panel">
          <div className="page-head">
            <h2>Uploaded Documents</h2>
            <Link className="btn" to="/documents">
              Open Document Manager
            </Link>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Type</th>
                  <th>OCR Status</th>
                  <th>Flags</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {documents.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="muted">
                      No documents uploaded for this claim yet.
                    </td>
                  </tr>
                ) : (
                  documents.map((doc) => (
                    <tr key={doc.id}>
                      <td>{doc.original_filename}</td>
                      <td>{doc.document_type_name || "Unknown"}</td>
                      <td>{doc.ocr_status}</td>
                      <td>
                        {[
                          doc.is_duplicate ? "Duplicate" : null,
                          doc.is_suspicious ? "Suspicious" : null,
                        ]
                          .filter(Boolean)
                          .join(", ") || "None"}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn"
                          onClick={() =>
                            apiDownloadFile(
                              `/api/documents/${doc.id}/download`,
                              doc.original_filename
                            ).catch((err) => setErrorMessage(err.message))
                          }
                        >
                          Download
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {activeTab === "Verification" && (
        <section className="panel">
          <h2>AI &amp; Field Verification (Decision-Support Only)</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Expected</th>
                  <th>Actual</th>
                  <th>Scores (OCR / Cls / Sim / Ver)</th>
                  <th>Outcome</th>
                  {isStaff && <th>Review</th>}
                </tr>
              </thead>
              <tbody>
                {verificationChecks.length === 0 ? (
                  <tr>
                    <td colSpan={isStaff ? 6 : 5} className="muted">
                      No verification results available yet.
                    </td>
                  </tr>
                ) : (
                  verificationChecks.map((row) => (
                    <tr key={row.id}>
                      <td>{row.check_name}</td>
                      <td>{row.expected_value || "—"}</td>
                      <td>{row.extracted_value || "—"}</td>
                      <td>
                        {row.ocr_confidence ?? "—"} / {row.classification_confidence ?? "—"} /{" "}
                        {row.similarity_score ?? "—"} / {row.verification_confidence ?? "—"}
                      </td>
                      <td>{row.verification_status}</td>
                      {isStaff && (
                        <td>
                          {row.is_human_reviewed ? (
                            <span className="badge blue">Reviewed</span>
                          ) : (
                            <button
                              type="button"
                              className="btn"
                              onClick={() => handleMarkReviewed(row.id)}
                            >
                              Mark Reviewed
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {activeTab === "Audit History" && (
        <section className="panel">
          <h2>Status &amp; Review History</h2>
          {history.length === 0 ? (
            <p className="small muted">No audit entries recorded yet.</p>
          ) : (
            history.map((entry) => (
              <div className="line-item" key={entry.id}>
                <span className="dot" />
                <div>
                  <strong>
                    {entry.action} {entry.is_ai_note ? "(AI Note)" : ""}
                  </strong>
                  <div className="small muted">
                    {entry.changed_by_name} · {entry.actor_role || "SYSTEM"} ·{" "}
                    {entry.created_at?.slice(0, 19).replace("T", " ")}
                    {entry.remarks ? ` — ${entry.remarks}` : ""}
                  </div>
                </div>
              </div>
            ))
          )}
        </section>
      )}
    </>
  );
}

export default ClaimDetails;
