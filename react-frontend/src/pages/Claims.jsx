import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

function Claims() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All statuses");
  const [typeFilter, setTypeFilter] = useState("All claim types");
  const [dateFilter, setDateFilter] = useState("");

  // Replace with FastAPI response from GET /api/claims
  const claims = [];

  const filteredClaims = useMemo(() => {
    const q = search.trim().toLowerCase();

    return claims.filter((item) => {
      const matchesQuery =
        !q ||
        item.claimId?.toLowerCase().includes(q) ||
        item.policyholder?.toLowerCase().includes(q) ||
        item.policyNumber?.toLowerCase().includes(q);

      const matchesStatus =
        statusFilter === "All statuses" || item.statusGroup === statusFilter;

      const matchesType =
        typeFilter === "All claim types" || item.claimType === typeFilter;

      const matchesDate = !dateFilter || item.submittedIso === dateFilter;

      return matchesQuery && matchesStatus && matchesType && matchesDate;
    });
  }, [claims, search, statusFilter, typeFilter, dateFilter]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS</div>
          <h1>Claims Management</h1>
          <p className="sub">
            Review, search and manage submitted life insurance claims.
          </p>
        </div>
      </div>

      <div className="toolbar">
        <input
          className="field"
          placeholder="Search claim ID, policyholder..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="select"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option>All statuses</option>
          <option>Pending</option>
          <option>Under Review</option>
          <option>Completed</option>
        </select>
        <select
          className="select"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
        >
          <option>All claim types</option>
          <option>Death Claim</option>
          <option>Maturity Claim</option>
        </select>
        <input
          className="field"
          type="date"
          value={dateFilter}
          onChange={(e) => setDateFilter(e.target.value)}
        />
        <Link className="btn primary" to="/claims/new">
          ＋ Register New Claim
        </Link>
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Claim ID</th>
                <th>Policy Number</th>
                <th>Policyholder</th>
                <th>Claim Type</th>
                <th>Submitted</th>
                <th>Assigned Officer</th>
                <th>Status</th>
                <th>Completeness</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {filteredClaims.length === 0 ? (
                <tr>
                  <td colSpan={9} className="muted">
                    No claims available yet.
                  </td>
                </tr>
              ) : (
                filteredClaims.map((item) => (
                  <tr key={item.claimId}>
                    <td>{item.claimId}</td>
                    <td>{item.policyNumber}</td>
                    <td>{item.policyholder}</td>
                    <td>{item.claimType}</td>
                    <td>{item.submitted}</td>
                    <td>{item.assignedOfficer}</td>
                    <td>
                      <span className={item.badgeClass || "badge blue"}>
                        {item.status}
                      </span>
                    </td>
                    <td>{item.completeness ?? "0%"}</td>
                    <td>
                      <Link className="btn" to={`/claims/${item.claimId}`}>
                        View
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

export default Claims;