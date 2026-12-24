import { useEffect, useState } from "react";
import { apiFetch } from "../api";

function Analytics() {
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch("/api/reports/summary")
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

  const statusRows = summary?.status_breakdown || [];
  const ml = summary?.ml_evaluation;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">REPORTING / ANALYTICS</div>
          <h1>Claims Reports &amp; AI Evaluation</h1>
          <p className="sub">
            Live claim metrics, OCR performance, missing-document stats, and Scikit-learn
            classifier evaluation results.
          </p>
        </div>
      </div>

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}

      <div className="grid stats">
        <div className="stat">
          <div className="label">Total Claims</div>
          <div className="value">{summary?.total_claims ?? 0}</div>
          <div className="note">
            Approved: {summary?.approved_claims ?? 0} · Rejected: {summary?.rejected_claims ?? 0}
          </div>
        </div>
        <div className="stat">
          <div className="label">Avg. Turnaround</div>
          <div className="value">{summary?.avgTurnaroundDays ?? "0"}d</div>
          <div className="note">Submitted to review</div>
        </div>
        <div className="stat">
          <div className="label">Avg. OCR Confidence</div>
          <div className="value">{summary?.ocrAccuracy ?? "0%"}</div>
          <div className="note">Tesseract 5.5.3 pipeline</div>
        </div>
        <div className="stat">
          <div className="label">Missing Documents</div>
          <div className="value">{summary?.missing_documents_total ?? 0}</div>
          <div className="note">
            Across {summary?.claims_with_missing_docs ?? 0} claim(s) · Avg completeness{" "}
            {summary?.completenessAvg ?? "0%"}
          </div>
        </div>
      </div>

      <div className="grid two-col">
        <section className="panel">
          <h2>Status Distribution</h2>
          {statusRows.length === 0 ? (
            <p className="small muted">No claims recorded yet.</p>
          ) : (
            statusRows.map((row) => (
              <div key={row.label}>
                <div className="metric-row">
                  <span>{row.label}</span>
                  <strong>{row.percent}%</strong>
                </div>
                <div className="progress">
                  <span style={{ width: `${row.percent}%`, background: row.color }} />
                </div>
              </div>
            ))
          )}
        </section>

        <section className="panel">
          <h2>OCR Status Breakdown</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>OCR Status</th>
                  <th>Documents</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(summary?.ocr_status_breakdown || {}).length === 0 ? (
                  <tr>
                    <td colSpan={2} className="muted">
                      No OCR runs yet.
                    </td>
                  </tr>
                ) : (
                  Object.entries(summary.ocr_status_breakdown).map(([st, cnt]) => (
                    <tr key={st}>
                      <td>{st}</td>
                      <td>{cnt}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {ml && (
        <section className="panel" style={{ marginTop: 16 }}>
          <h2>Scikit-learn Document Classifier Evaluation</h2>
          <p className="small muted" style={{ marginBottom: 12 }}>
            {ml.model_name} · Train: {ml.train_samples} / Test: {ml.test_samples} samples ·{" "}
            {ml.dataset_note}
          </p>
          <div className="grid stats" style={{ marginBottom: 16 }}>
            <div className="stat">
              <div className="label">Accuracy</div>
              <div className="value">{(ml.accuracy * 100).toFixed(1)}%</div>
            </div>
            <div className="stat">
              <div className="label">Macro Precision</div>
              <div className="value">{(ml.macro_precision * 100).toFixed(1)}%</div>
            </div>
            <div className="stat">
              <div className="label">Macro Recall</div>
              <div className="value">{(ml.macro_recall * 100).toFixed(1)}%</div>
            </div>
            <div className="stat">
              <div className="label">Macro F1</div>
              <div className="value">{(ml.macro_f1 * 100).toFixed(1)}%</div>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Category</th>
                  <th>Precision</th>
                  <th>Recall</th>
                  <th>F1-Score</th>
                  <th>Test Support</th>
                </tr>
              </thead>
              <tbody>
                {ml.per_class.map((row) => (
                  <tr key={row.label}>
                    <td>{row.label}</td>
                    <td>{(row.precision * 100).toFixed(1)}%</td>
                    <td>{(row.recall * 100).toFixed(1)}%</td>
                    <td>{(row.f1_score * 100).toFixed(1)}%</td>
                    <td>{row.support}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

export default Analytics;
