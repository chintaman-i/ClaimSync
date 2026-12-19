import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

const INITIAL_FORM = {
  full_name: "",
  date_of_birth: "",
  gender: "Male",
  email: "",
  phone: "",
  address: "",
  kyc_status: "PENDING",
};

function Policyholders() {
  const { user } = useAuth();
  const isStaff = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"].includes(user?.roleCode);

  const [search, setSearch] = useState("");
  const [policyholders, setPolicyholders] = useState([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(INITIAL_FORM);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [saving, setSaving] = useState(false);

  const loadHolders = useCallback(async () => {
    setError("");
    try {
      const rows = await apiFetch("/api/policyholders");
      setPolicyholders(
        rows.map((h) => ({
          id: h.id,
          holderId: h.holder_code,
          name: h.full_name,
          email: h.email,
          phone: h.phone,
          activePolicies: h.active_policies,
          kycStatus: h.kyc_status,
        }))
      );
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadHolders();
  }, [loadHolders]);

  async function handleCreate(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setSaving(true);
    try {
      const created = await apiFetch("/api/customers", {
        method: "POST",
        body: JSON.stringify({
          full_name: form.full_name.trim(),
          date_of_birth: form.date_of_birth || null,
          gender: form.gender || null,
          email: form.email.trim() || null,
          phone: form.phone.trim() || null,
          address: form.address.trim() || null,
          kyc_status: form.kyc_status,
        }),
      });
      setSuccess(`Registered policyholder ${created.holder_code} (${created.full_name}).`);
      setForm(INITIAL_FORM);
      setShowForm(false);
      await loadHolders();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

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
        <div style={{ display: "flex", gap: 8 }}>
          {isStaff && (
            <button
              type="button"
              className="btn primary"
              onClick={() => {
                setShowForm((p) => !p);
                setError("");
                setSuccess("");
              }}
            >
              {showForm ? "Close Form" : "＋ Add Policyholder"}
            </button>
          )}
          <Link className="btn" to="/policies">
            View Policies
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
        <form className="panel" style={{ marginBottom: 16 }} onSubmit={handleCreate}>
          <h2>Register Policyholder</h2>
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="phName">Full Name</label>
              <input
                id="phName"
                value={form.full_name}
                onChange={(e) => setForm((p) => ({ ...p, full_name: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="phDob">Date of Birth</label>
              <input
                id="phDob"
                type="date"
                value={form.date_of_birth}
                onChange={(e) => setForm((p) => ({ ...p, date_of_birth: e.target.value }))}
              />
            </div>
            <div className="form-group">
              <label htmlFor="phEmail">Email</label>
              <input
                id="phEmail"
                type="email"
                value={form.email}
                onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))}
              />
            </div>
            <div className="form-group">
              <label htmlFor="phPhone">Phone</label>
              <input
                id="phPhone"
                value={form.phone}
                onChange={(e) => setForm((p) => ({ ...p, phone: e.target.value }))}
              />
            </div>
            <div className="form-group">
              <label htmlFor="phGender">Gender</label>
              <select
                id="phGender"
                value={form.gender}
                onChange={(e) => setForm((p) => ({ ...p, gender: e.target.value }))}
              >
                <option>Male</option>
                <option>Female</option>
                <option>Other</option>
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="phKyc">KYC Status</label>
              <select
                id="phKyc"
                value={form.kyc_status}
                onChange={(e) => setForm((p) => ({ ...p, kyc_status: e.target.value }))}
              >
                <option value="PENDING">PENDING</option>
                <option value="VERIFIED">VERIFIED</option>
                <option value="REJECTED">REJECTED</option>
              </select>
            </div>
            <div className="form-group full">
              <label htmlFor="phAddress">Address</label>
              <input
                id="phAddress"
                value={form.address}
                onChange={(e) => setForm((p) => ({ ...p, address: e.target.value }))}
              />
            </div>
          </div>
          <div style={{ marginTop: 16 }}>
            <button type="submit" className="btn primary" disabled={saving}>
              {saving ? "Saving..." : "Save Policyholder"}
            </button>
          </div>
        </form>
      )}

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
                    <td>{holder.kycStatus || "PENDING"}</td>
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
