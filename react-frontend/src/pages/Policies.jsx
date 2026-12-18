import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

function Policies() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All statuses");

  // Replace with FastAPI response from GET /api/policies
  const policies = [];

  const filteredPolicies = useMemo(() => {
    const q = search.trim().toLowerCase();

    return policies.filter((policy) => {
      const matchesQuery =
        !q ||
        policy.policyNumber?.toLowerCase().includes(q) ||
        policy.policyholder?.toLowerCase().includes(q) ||
        policy.planName?.toLowerCase().includes(q);
      const matchesStatus =
        statusFilter === "All statuses" || policy.status === statusFilter;
      return matchesQuery && matchesStatus;
    });
  }, [policies, search, statusFilter]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">MASTER DATA / POLICIES</div>
          <h1>Policies</h1>
          <p className="sub">
            Inspect coverage plans, sum assured, status, and claim eligibility.
          </p>
        </div>
        <Link className="btn primary" to="/claims/new">
          ＋ Register Claim
        </Link>
      </div>

      <div className="toolbar">
        <input
          className="field"
          placeholder="Search policy number, plan, or holder..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="select"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option>All statuses</option>
          <option>Active</option>
          <option>Lapsed</option>
          <option>Matured</option>
        </select>
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Policy Number</th>
                <th>Policyholder</th>
                <th>Plan Name</th>
                <th>Sum Assured</th>
                <th>Status</th>
                <th>Issued Date</th>
              </tr>
            </thead>
            <tbody>
              {filteredPolicies.length === 0 ? (
                <tr>
                  <td colSpan={6} className="muted">
                    No policies available yet.
                  </td>
                </tr>
              ) : (
                filteredPolicies.map((policy) => (
                  <tr key={policy.policyNumber}>
                    <td>{policy.policyNumber}</td>
                    <td>{policy.policyholder}</td>
                    <td>{policy.planName}</td>
                    <td>{policy.sumAssured ?? "—"}</td>
                    <td>{policy.status}</td>
                    <td>{policy.issuedDate || "—"}</td>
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

export default Policies;