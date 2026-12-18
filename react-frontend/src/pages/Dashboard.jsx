import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const EMPTY_STATS = [
  { label: "Total Claims", value: "0", note: "Awaiting backend data" },
  { label: "Pending Claims", value: "0", note: "Awaiting backend data" },
  { label: "Under Review", value: "0", note: "Awaiting backend data" },
  { label: "Completed Claims", value: "0", note: "Awaiting backend data" },
];

const EMPTY_MONTHS = ["May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"];

const STATUS_BREAKDOWN = [
  { label: "Completed", percent: 0, color: "#2563eb" },
  { label: "Pending", percent: 0, color: "#d97706" },
  { label: "Under review", percent: 0, color: "#0d9488" },
];

function Dashboard() {
  const { user } = useAuth();
  const firstName = user?.name?.split(/\s+/)[0] || "there";

  const recentClaims = [];
  const pendingFollowups = [];

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS</div>
          <h1>Dashboard</h1>
          <p className="sub">
            Good morning, {firstName}. Here is your claims operations overview.
          </p>
        </div>
      </div>

      <div className="grid stats">
        {EMPTY_STATS.map((item) => (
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
            {EMPTY_MONTHS.map((month) => (
              <div className="bar" key={month} style={{ height: "4%" }} />
            ))}
          </div>
          <div className="bar-labels">
            {EMPTY_MONTHS.map((month) => (
              <span key={month}>{month}</span>
            ))}
          </div>
        </section>

        <section className="panel">
          <h2>Claims by Status</h2>
          {STATUS_BREAKDOWN.map((row) => (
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
                      <td>{claim.id}</td>
                      <td>{claim.holder}</td>
                      <td>{claim.submitted}</td>
                      <td>{claim.status}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <h2>Pending Follow-ups</h2>
          {pendingFollowups.length === 0 ? (
            <p className="small muted">No pending follow-ups.</p>
          ) : (
            pendingFollowups.map((item) => (
              <div className="line-item" key={item.id}>
                <span className="dot" />
                <div>
                  <strong>{item.title}</strong>
                  <div className="small muted">{item.meta}</div>
                </div>
              </div>
            ))
          )}
        </section>
      </div>
    </>
  );
}

export default Dashboard;