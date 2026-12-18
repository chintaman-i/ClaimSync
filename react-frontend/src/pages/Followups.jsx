import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

function Followups() {
  const [search, setSearch] = useState("");
  const [stateFilter, setStateFilter] = useState("All follow-ups");

  // Replace with FastAPI response from GET /api/followups
  const followups = [];

  const filteredFollowups = useMemo(() => {
    const q = search.trim().toLowerCase();

    return followups.filter((item) => {
      const matchesQuery =
        !q ||
        item.claimId?.toLowerCase().includes(q) ||
        item.title?.toLowerCase().includes(q);
      const matchesState =
        stateFilter === "All follow-ups" || item.status === stateFilter;
      return matchesQuery && matchesState;
    });
  }, [followups, search, stateFilter]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / FOLLOW-UPS</div>
          <h1>Follow-ups</h1>
          <p className="sub">
            Track pending document requests, nominee confirmations, and due
            dates.
          </p>
        </div>
        <Link className="btn" to="/claims">
          View Claims
        </Link>
      </div>

      <div className="toolbar">
        <input
          className="field"
          placeholder="Search claim ID or follow-up item..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="select"
          value={stateFilter}
          onChange={(e) => setStateFilter(e.target.value)}
        >
          <option>All follow-ups</option>
          <option>Open</option>
          <option>Overdue</option>
          <option>Resolved</option>
        </select>
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Claim ID</th>
                <th>Item</th>
                <th>Owner</th>
                <th>Due Date</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {filteredFollowups.length === 0 ? (
                <tr>
                  <td colSpan={5} className="muted">
                    No follow-ups scheduled yet.
                  </td>
                </tr>
              ) : (
                filteredFollowups.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Link to={`/claims/${item.claimId}`}>{item.claimId}</Link>
                    </td>
                    <td>{item.title}</td>
                    <td>{item.owner || "Unassigned"}</td>
                    <td>{item.dueDate || "—"}</td>
                    <td>{item.status}</td>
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

export default Followups;