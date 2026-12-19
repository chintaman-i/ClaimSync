import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api";

function ReviewQueue() {
  const [search, setSearch] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("All priorities");
  const [queueItems, setQueueItems] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch("/api/claims/review-queue")
      .then((rows) => {
        if (!active) return;
        setQueueItems(
          rows.map((c) => ({
            claimId: c.claim_number,
            policyholder: c.policyholder_name || "—",
            claimType: c.claim_type_name || "Death Claim",
            priority: c.priority,
            completeness: `${Number(c.completeness_score || 0).toFixed(0)}%`,
            assignedOfficer: c.assigned_officer_name || "Unassigned",
          }))
        );
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();

    return queueItems.filter((item) => {
      const matchesQuery =
        !q ||
        item.claimId?.toLowerCase().includes(q) ||
        item.policyholder?.toLowerCase().includes(q);
      const matchesPriority =
        priorityFilter === "All priorities" ||
        item.priority?.toLowerCase() === priorityFilter.toLowerCase();
      return matchesQuery && matchesPriority;
    });
  }, [queueItems, search, priorityFilter]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / REVIEW QUEUE</div>
          <h1>Review Queue</h1>
          <p className="sub">
            Claims awaiting reviewer assessment, completeness sign-off, or
            follow-up.
          </p>
        </div>
        <Link className="btn" to="/claims">
          All Claims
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
          placeholder="Search claim ID or policyholder..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="select"
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
        >
          <option>All priorities</option>
          <option>High</option>
          <option>Medium</option>
          <option>Normal</option>
        </select>
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Claim ID</th>
                <th>Policyholder</th>
                <th>Claim Type</th>
                <th>Priority</th>
                <th>Completeness</th>
                <th>Assigned To</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {filteredItems.length === 0 ? (
                <tr>
                  <td colSpan={7} className="muted">
                    No claims waiting in the review queue.
                  </td>
                </tr>
              ) : (
                filteredItems.map((item) => (
                  <tr key={item.claimId}>
                    <td>{item.claimId}</td>
                    <td>{item.policyholder}</td>
                    <td>{item.claimType}</td>
                    <td>{item.priority}</td>
                    <td>{item.completeness ?? "0%"}</td>
                    <td>{item.assignedOfficer || "Unassigned"}</td>
                    <td>
                      <Link className="btn" to={`/claims/${item.claimId}`}>
                        Review
                      </Link>
                    </td>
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

export default ReviewQueue;
