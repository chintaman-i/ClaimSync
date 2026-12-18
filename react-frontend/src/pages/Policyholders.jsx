import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

function Policyholders() {
  const [search, setSearch] = useState("");

  // Replace with FastAPI response from GET /api/policyholders
  const policyholders = [];

  const filteredPolicyholders = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return policyholders;

    return policyholders.filter(
      (holder) =>
        holder.name?.toLowerCase().includes(q) ||
        holder.holderId?.toLowerCase().includes(q) ||
        holder.email?.toLowerCase().includes(q) ||
        holder.phone?.toLowerCase().includes(q)
    );
  }, [policyholders, search]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">MASTER DATA / POLICYHOLDERS</div>
          <h1>Policyholders</h1>
          <p className="sub">
            Look up insured profiles, contact details, and linked policies.
          </p>
        </div>
        <Link className="btn" to="/policies">
          View Policies
        </Link>
      </div>

      <div className="toolbar">
        <input
          className="field"
          placeholder="Search name, ID, email, or phone..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Holder ID</th>
                <th>Name</th>
                <th>Email</th>
                <th>Phone</th>
                <th>Active Policies</th>
                <th>KYC Status</th>
              </tr>
            </thead>
            <tbody>
              {filteredPolicyholders.length === 0 ? (
                <tr>
                  <td colSpan={6} className="muted">
                    No policyholders available yet.
                  </td>
                </tr>
              ) : (
                filteredPolicyholders.map((holder) => (
                  <tr key={holder.holderId}>
                    <td>{holder.holderId}</td>
                    <td>{holder.name}</td>
                    <td>{holder.email || "—"}</td>
                    <td>{holder.phone || "—"}</td>
                    <td>{holder.activePolicies ?? 0}</td>
                    <td>{holder.kycStatus || "Pending"}</td>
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

export default Policyholders;
