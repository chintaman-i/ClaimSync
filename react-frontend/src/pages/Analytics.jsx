const MONTHS = ["May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"];

const STATUS_ROWS = [
  { label: "Approved / Completed", percent: 0, color: "#16a34a" },
  { label: "Under Review", percent: 0, color: "#2563eb" },
  { label: "Pending Documents", percent: 0, color: "#d97706" },
  { label: "Needs Attention", percent: 0, color: "#dc2626" },
];

function Analytics() {
  // Replace with FastAPI response from GET /api/reports/summary
  const metrics = {
    avgTurnaroundDays: "0",
    ocrAccuracy: "0%",
    completenessAvg: "0%",
    pendingFollowups: 0,
  };

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">REPORTING / ANALYTICS</div>
          <h1>Claims Reports &amp; Analytics</h1>
          <p className="sub">
            Operational turnaround metrics, OCR confidence, and status
            distribution.
          </p>
        </div>
      </div>

      <div className="grid stats">
        <div className="stat">
          <div className="label">Avg. Turnaround</div>
          <div className="value">{metrics.avgTurnaroundDays}d</div>
          <div className="note">Awaiting backend metrics</div>
        </div>
        <div className="stat">
          <div className="label">OCR Accuracy</div>
          <div className="value">{metrics.ocrAccuracy}</div>
          <div className="note">Tesseract pipeline</div>
        </div>
        <div className="stat">
          <div className="label">Avg. Completeness</div>
          <div className="value">{metrics.completenessAvg}</div>
          <div className="note">Across active claims</div>
        </div>
        <div className="stat">
          <div className="label">Open Follow-ups</div>
          <div className="value">{metrics.pendingFollowups}</div>
          <div className="note">Pending resolution</div>
        </div>
      </div>

      <div className="grid two-col">
        <section className="panel">
          <h2>Monthly Claim Volume</h2>
          <div className="bar-chart">
            {MONTHS.map((month) => (
              <div className="bar" key={month} style={{ height: "4%" }} />
            ))}
          </div>
          <div className="bar-labels">
            {MONTHS.map((month) => (
              <span key={month}>{month}</span>
            ))}
          </div>
        </section>

        <section className="panel">
          <h2>Status Distribution</h2>
          {STATUS_ROWS.map((row) => (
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
    </>
  );
}

export default Analytics;