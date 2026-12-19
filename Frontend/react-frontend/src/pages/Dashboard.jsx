import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { apiFetch } from "../api";

const EMPTY_MONTHS = ["May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"];

const DEFAULT_BREAKDOWN = [
  { label: "Completed", percent: 0, color: "#2563eb" },
  { label: "Pending", percent: 0, color: "#d97706" },
  { label: "Under review", percent: 0, color: "#0d9488" },
];

function Dashboard() {
  const { user } = useAuth();
  const firstName = user?.name?.split(/\s+/)[0] || "there";
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch("/api/dashboard/summary")
      .then((data) => {
        if (active) setSummary(data);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  const stats = [
    { label: "Total Claims", value: String(summary?.total_claims ?? 0), note: summary ? "" : "Loading..." },
    { label: "Pending Claims", value: String(summary?.pending_claims ?? 0), note: "Draft / Submitted / Pending docs" },
    { label: "Under Review", value: String(summary?.under_review_claims ?? 0), note: `${summary?.flagged_claims ?? 0} flagged for attention` },
    { label: "Completed Claims", value: String(summary?.completed_claims ?? 0), note: "Approved / Rejected / Settled" },
  ];

  const statusBreakdown = summary?.status_breakdown || DEFAULT_BREAKDOWN;
  const recentClaims = summary?.recent_claims || [];

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS</div>
          <h1>Dashboard</h1>
          <p className="sub">
            Welcome, {firstName}. Here is your claims operations overview.
          </p>
        </div>
      </div>

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}

      <div className="grid stats">
        {stats.map((item) => (
          <div className="stat" key={item.label}>
            <div className="label">{item.label}</div>
            <div className="value">{item.value}</div>
            <div className="note">{item.note}</div>
          </div>
        ))}
      </div>

      <div className="grid two-col">
        <section className="panel">
          <h2>Claims Processing Overview</h2>
          <div className="bar-chart">
            {EMPTY_MONTHS.map((month, idx) => {
              const height = summary?.total_claims
                ? Math.min(95, Math.max(8, idx === EMPTY_MONTHS.length - 1 ? summary.total_claims * 15 : 8))
                : 4;
              return <div className="bar" key={month} style={{ height: `${height}%` }} />;
            })}
          </div>
          <div className="bar-labels">
            {EMPTY_MONTHS.map((month) => (
              <span key={month}>{month}</span>
            ))}
          </div>
        </section>

        <section className="panel">
          <h2>Claims by Status</h2>
          {statusBreakdown.map((row) => (
            <div key={row.label}>
              <div className="metric-row">
                <span>{row.label}</span>
                <strong>{row.percent}%</strong>
              </div>
              <div className="progress">
                <span
                  style={{ width: `${row.percent}%`, background: row.color }}
                />
              </div>
            </div>
          ))}
        </section>
      </div>

      <div className="grid two-col">
        <section className="panel">
          <div className="page-head">
            <h2>Recent Claims</h2>
            <Link className="btn" to="/claims">
              View all claims
            </Link>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Claim ID</th>
                  <th>Policyholder</th>
                  <th>Submitted</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {recentClaims.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="muted">
                      No claims loaded yet.
                    </td>
                  </tr>
                ) : (
                  recentClaims.map((claim) => (
                    <tr key={claim.id}>
                      <td>
                        <Link to={`/claims/${claim.id}`}>{claim.id}</Link>
                      </td>
                      <td>{claim.holder}</td>
                      <td>{claim.submitted}</td>
                      <td>
                        <span className="badge blue">{claim.status}</span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <h2>Quality Snapshot</h2>
          <div className="line-item">
            <span className="dot" />
            <div>
              <strong>Average Completeness: {summary?.completenessAvg ?? "0%"}</strong>
              <div className="small muted">Based on required documents per claim type</div>
            </div>
          </div>
          <div className="line-item">
            <span className="dot" />
            <div>
              <strong>Average OCR Confidence: {summary?.ocrAccuracy ?? "0%"}</strong>
              <div className="small muted">Decision-support indicator only</div>
            </div>
          </div>
        </section>
      </div>
    </>
  );
}

export default Dashboard;
