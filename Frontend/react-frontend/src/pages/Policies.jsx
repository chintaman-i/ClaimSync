import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

const INITIAL_POLICY_FORM = {
  policy_number: "",
  policyholder_id: "",
  plan_name: "",
  policy_type: "Whole Life Plan",
  sum_assured: "",
  premium_amount: "",
  start_date: "",
  maturity_date: "",
  status: "ACTIVE",
};

const STATUS_BADGE_MAP = {
  ACTIVE: "badge green",
  LAPSED: "badge amber",
  MATURED: "badge blue",
  CLAIMED: "badge teal",
  SURRENDERED: "badge red",
  CANCELLED: "badge red",
};

function formatCurrency(value) {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value);
  return `₹${num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatStatusLabel(status) {
  if (!status) return "—";
  return status.charAt(0).toUpperCase() + status.slice(1).toLowerCase();
}

function Policies() {
  const { user } = useAuth();
  const isStaff = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"].includes(user?.roleCode);
  const isClaimant = user?.roleCode === "CLAIMANT";

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All statuses");
  const [policies, setPolicies] = useState([]);
  const [selectedPolicy, setSelectedPolicy] = useState(null);
  const [policyholders, setPolicyholders] = useState([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(INITIAL_POLICY_FORM);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [saving, setSaving] = useState(false);

  const loadPolicies = useCallback(async () => {
    setError("");
    try {
      const rows = await apiFetch("/api/policies");
      setPolicies(
        rows.map((p) => ({
          id: p.id,
          policyNumber: p.policy_number,
          policyholder: p.policyholder_name || "—",
          planName: p.plan_name,
          policyType: p.policy_type,
          sumAssured: p.sum_assured,
          premiumAmount: p.premium_amount,
          premiumFrequency: p.premium_frequency,
          status: p.status,
          issuedDate: p.start_date,
          maturityDate: p.maturity_date,
          relationship:
            p.user_relationship === "POLICYHOLDER"
              ? "Policyholder"
              : p.user_relationship === "NOMINEE"
                ? "Registered Nominee"
                : p.user_relationship === "BOTH"
                  ? "Policyholder & Nominee"
                  : p.user_relationship || "—",
        }))
      );
      if (isStaff) {
        const phRows = await apiFetch("/api/policyholders");
        setPolicyholders(phRows);
        if (!form.policyholder_id && phRows.length > 0) {
          setForm((prev) => ({ ...prev, policyholder_id: String(phRows[0].id) }));
        }
      }
    } catch (err) {
      setError(err.message);
    }
  }, [isStaff, form.policyholder_id]);

  useEffect(() => {
    loadPolicies();
  }, [loadPolicies]);

  async function handleCreatePolicy(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setSaving(true);
    try {
      const created = await apiFetch("/api/policies", {
        method: "POST",
        body: JSON.stringify({
          policy_number: form.policy_number.trim(),
          policyholder_id: Number(form.policyholder_id),
          plan_name: form.plan_name.trim(),
          policy_type: form.policy_type,
          sum_assured: Number(form.sum_assured),
          premium_amount: form.premium_amount ? Number(form.premium_amount) : null,
          start_date: form.start_date,
          maturity_date: form.maturity_date || null,
          status: form.status,
        }),
      });
      setSuccess(`Created policy ${created.policy_number}.`);
      setForm({ ...INITIAL_POLICY_FORM, policyholder_id: form.policyholder_id });
      setShowForm(false);
      await loadPolicies();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  const filteredPolicies = useMemo(() => {
    const q = search.trim().toLowerCase();
    return policies.filter((policy) => {
      const matchesQuery =
        !q ||
        policy.policyNumber?.toLowerCase().includes(q) ||
        policy.policyholder?.toLowerCase().includes(q) ||
        policy.planName?.toLowerCase().includes(q);
      const matchesStatus =
        statusFilter === "All statuses" ||
        policy.status?.toLowerCase() === statusFilter.toLowerCase();
      return matchesQuery && matchesStatus;
    });
  }, [policies, search, statusFilter]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">
            {isClaimant ? "CLAIMANT PORTAL / MY POLICIES" : "MASTER DATA / POLICIES"}
          </div>
          <h1>{isClaimant ? "My Policies" : "Policies"}</h1>
          <p className="sub">
            {isClaimant
              ? "View only policies linked to your account as Policyholder or Registered Nominee."
              : "Inspect coverage plans, sum assured, status, and claim eligibility."}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {isClaimant && (
            <Link className="btn" to="/policies/register">
              ＋ Register Policy
            </Link>
          )}
          {isStaff && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setShowForm((p) => !p);
                setError("");
                setSuccess("");
              }}
            >
              {showForm ? "Close Form" : "＋ Create Policy"}
            </button>
          )}
          <Link className="btn primary" to="/claims/new">
            ＋ Register Claim
          </Link>
        </div>
      </div>

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}
      {success && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {success}
        </div>
      )}

      {isStaff && showForm && (
        <form className="panel" style={{ marginBottom: 16 }} onSubmit={handleCreatePolicy}>
          <h2>Create Insurance Policy</h2>
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="polNum">Policy Number</label>
              <input
                id="polNum"
                placeholder="e.g. LIC-DEMO-2026-004"
                value={form.policy_number}
                onChange={(e) => setForm((p) => ({ ...p, policy_number: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="polHolder">Policyholder</label>
              <select
                id="polHolder"
                value={form.policyholder_id}
                onChange={(e) => setForm((p) => ({ ...p, policyholder_id: e.target.value }))}
                required
              >
                {policyholders.map((ph) => (
                  <option key={ph.id} value={ph.id}>
                    {ph.holder_code} — {ph.full_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="polPlan">Plan Name</label>
              <input
                id="polPlan"
                value={form.plan_name}
                onChange={(e) => setForm((p) => ({ ...p, plan_name: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="polType">Policy Type</label>
              <select
                id="polType"
                value={form.policy_type}
                onChange={(e) => setForm((p) => ({ ...p, policy_type: e.target.value }))}
              >
                <option>Whole Life Plan</option>
                <option>Term Life Plan</option>
                <option>Endowment Plan</option>
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="polSum">Sum Assured</label>
              <input
                id="polSum"
                type="number"
                min="1"
                step="0.01"
                value={form.sum_assured}
                onChange={(e) => setForm((p) => ({ ...p, sum_assured: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="polPrem">Annual Premium (optional)</label>
              <input
                id="polPrem"
                type="number"
                min="0"
                step="0.01"
                value={form.premium_amount}
                onChange={(e) => setForm((p) => ({ ...p, premium_amount: e.target.value }))}
              />
            </div>
            <div className="form-group">
              <label htmlFor="polStart">Start Date</label>
              <input
                id="polStart"
                type="date"
                value={form.start_date}
                onChange={(e) => setForm((p) => ({ ...p, start_date: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="polMaturity">Maturity Date (optional)</label>
              <input
                id="polMaturity"
                type="date"
                value={form.maturity_date}
                onChange={(e) => setForm((p) => ({ ...p, maturity_date: e.target.value }))}
              />
            </div>
          </div>
          <div style={{ marginTop: 16 }}>
            <button type="submit" className="btn primary" disabled={saving}>
              {saving ? "Saving..." : "Save Policy"}
            </button>
          </div>
        </form>
      )}

      <div className="toolbar" style={{ marginBottom: 16 }}>
        <input
          className="field"
          style={{ flex: "1 1 280px", maxWidth: 420 }}
          placeholder="Search by policy number or policyholder name..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="select"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="All statuses">All statuses</option>
          <option value="ACTIVE">Active</option>
          <option value="LAPSED">Lapsed</option>
          <option value="MATURED">Matured</option>
          <option value="CLAIMED">Claimed</option>
          <option value="SURRENDERED">Surrendered</option>
          <option value="CANCELLED">Cancelled</option>
        </select>
        {(search.trim() || statusFilter !== "All statuses") && (
          <button
            type="button"
            className="btn ghost"
            onClick={() => {
              setSearch("");
              setStatusFilter("All statuses");
            }}
          >
            Clear Filters
          </button>
        )}
        <span className="small muted" style={{ marginLeft: "auto" }}>
          Showing {filteredPolicies.length} of {policies.length}{" "}
          {policies.length === 1 ? "policy" : "policies"}
        </span>
      </div>

      <section className="panel" style={{ padding: 0, overflow: "hidden" }}>
        <div className="table-wrap">
          <table style={{ width: "100%" }}>
            <thead>
              <tr>
                <th style={{ minWidth: 165, paddingLeft: 18 }}>Policy Number</th>
                <th style={{ minWidth: 190 }}>Policyholder</th>
                <th style={{ minWidth: 210 }}>Plan Name</th>
                <th style={{ minWidth: 135, textAlign: "right" }}>Sum Assured</th>
                <th style={{ minWidth: 110, textAlign: "center" }}>Status</th>
                <th style={{ minWidth: 115 }}>Issued Date</th>
                {isClaimant && <th style={{ minWidth: 155 }}>Your Relationship</th>}
                <th style={{ minWidth: 110, textAlign: "right", paddingRight: 18 }}>
                  Action
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredPolicies.length === 0 ? (
                <tr>
                  <td
                    colSpan={isClaimant ? 8 : 7}
                    className="muted"
                    style={{ textAlign: "center", padding: "28px 16px" }}
                  >
                    {policies.length === 0
                      ? "No policies available yet."
                      : "No policies match your current search or status filter."}
                  </td>
                </tr>
              ) : (
                filteredPolicies.map((policy) => {
                  const isSelected = selectedPolicy?.id === policy.id;
                  const badgeClass =
                    STATUS_BADGE_MAP[policy.status?.toUpperCase()] || "badge";
                  return (
                    <tr
                      key={policy.policyNumber}
                      style={isSelected ? { background: "#F0F6FF" } : undefined}
                    >
                      <td style={{ paddingLeft: 18, fontWeight: 600, color: "#142B4A" }}>
                        {policy.policyNumber}
                      </td>
                      <td>{policy.policyholder}</td>
                      <td style={{ whiteSpace: "normal", lineHeight: 1.35 }}>
                        <div style={{ fontWeight: 500 }}>{policy.planName}</div>
                        {policy.policyType && (
                          <div className="small muted">{policy.policyType}</div>
                        )}
                      </td>
                      <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                        {formatCurrency(policy.sumAssured)}
                      </td>
                      <td style={{ textAlign: "center" }}>
                        <span className={badgeClass}>
                          {formatStatusLabel(policy.status)}
                        </span>
                      </td>
                      <td className="muted">{policy.issuedDate || "—"}</td>
                      {isClaimant && (
                        <td>
                          <span className="badge blue">{policy.relationship}</span>
                        </td>
                      )}
                      <td style={{ textAlign: "right", paddingRight: 18 }}>
                        <button
                          type="button"
                          className="btn"
                          onClick={() =>
                            setSelectedPolicy(isSelected ? null : policy)
                          }
                        >
                          {isSelected ? "Hide" : "View Details"}
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {selectedPolicy && (
        <section className="panel" style={{ marginTop: 16 }}>
          <div className="page-head">
            <h2>Policy Details: {selectedPolicy.policyNumber}</h2>
            <div style={{ display: "flex", gap: 8 }}>
              <Link className="btn primary" to="/claims/new">
                Register Claim
              </Link>
              <Link className="btn" to="/nominees">
                {isClaimant ? "My Nominees" : "View Nominees"}
              </Link>
              <button
                type="button"
                className="btn"
                onClick={() => setSelectedPolicy(null)}
              >
                Close
              </button>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <tbody>
                <tr>
                  <th>Policy Number</th>
                  <td>{selectedPolicy.policyNumber}</td>
                </tr>
                <tr>
                  <th>Your Relationship</th>
                  <td>
                    <span className="badge blue">{selectedPolicy.relationship}</span>
                  </td>
                </tr>
                <tr>
                  <th>Policyholder Name</th>
                  <td>{selectedPolicy.policyholder}</td>
                </tr>
                <tr>
                  <th>Plan Name / Type</th>
                  <td>
                    {selectedPolicy.planName} ({selectedPolicy.policyType || "—"})
                  </td>
                </tr>
                <tr>
                  <th>Sum Assured</th>
                  <td>{formatCurrency(selectedPolicy.sumAssured)}</td>
                </tr>
                <tr>
                  <th>Premium</th>
                  <td>
                    {selectedPolicy.premiumAmount != null
                      ? formatCurrency(selectedPolicy.premiumAmount)
                      : "—"}{" "}
                    ({selectedPolicy.premiumFrequency || "—"})
                  </td>
                </tr>
                <tr>
                  <th>Status</th>
                  <td>
                    <span
                      className={
                        STATUS_BADGE_MAP[selectedPolicy.status?.toUpperCase()] || "badge"
                      }
                    >
                      {formatStatusLabel(selectedPolicy.status)}
                    </span>
                  </td>
                </tr>
                <tr>
                  <th>Issued Date</th>
                  <td>{selectedPolicy.issuedDate || "—"}</td>
                </tr>
                <tr>
                  <th>Maturity Date</th>
                  <td>{selectedPolicy.maturityDate || "—"}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

export default Policies;
