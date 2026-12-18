import { useState } from "react";
import { Link, useParams } from "react-router-dom";

const TABS = ["Overview", "Documents", "Verification", "Audit History"];

function ClaimDetails() {
  const { claimId } = useParams();
  const activeClaimId = claimId || "CLM-2026-00125";

  const [activeTab, setActiveTab] = useState("Overview");
  const [reviewNote, setReviewNote] = useState("");
  const [statusMessage, setStatusMessage] = useState("");

  // Replace with FastAPI response from GET /api/claims/{claimId}
  const claim = {
    claimId: activeClaimId,
    policyNumber: "—",
    policyholder: "—",
    claimType: "—",
    submittedDate: "—",
    status: "Pending Sync",
    completeness: "0%",
    assignedOfficer: "Unassigned",
    amount: "—",
  };

  const documents = [];
  const verificationChecks = [];
  const history = [];

  function handleDecisionAction(label) {
    setStatusMessage(
      `${label} queued locally. Wire to PATCH /api/claims/${activeClaimId}/status to record in claim_status_history.`
    );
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
                    <th>Status</th>
                    <td>
                      <span className="badge blue">{claim.status}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <h2>Reviewer Decision Notes</h2>
            <div className="form-group">
              <label htmlFor="reviewNote">Internal Note</label>
              <textarea
                id="reviewNote"
                rows={4}
                placeholder="Add verification notes or follow-up reason..."
                value={reviewNote}
                onChange={(e) => setReviewNote(e.target.value)}
              />
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn primary"
                onClick={() => handleDecisionAction("Mark Under Review")}
              >
                Mark Under Review
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => handleDecisionAction("Request Documents")}
              >
                Request Documents
              </button>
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
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {documents.length === 0 ? (
                  <tr>
                    <td colSpan={3} className="muted">
                      No documents loaded for this claim yet.
                    </td>
                  </tr>
                ) : (
                  documents.map((doc) => (
                    <tr key={doc.id}>
                      <td>{doc.name}</td>
                      <td>{doc.type}</td>
                      <td>{doc.status}</td>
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
          <h2>AI &amp; Field Verification</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Expected</th>
                  <th>Actual</th>
                  <th>Outcome</th>
                </tr>
              </thead>
              <tbody>
                {verificationChecks.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="muted">
                      No verification results available yet.
                    </td>
                  </tr>
                ) : (
                  verificationChecks.map((row) => (
                    <tr key={row.id}>
                      <td>{row.check}</td>
                      <td>{row.expected}</td>
                      <td>{row.actual}</td>
                      <td>{row.outcome}</td>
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
                  <strong>{entry.action}</strong>
                  <div className="small muted">{entry.meta}</div>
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