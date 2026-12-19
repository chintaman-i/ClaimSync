import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

const INITIAL_FORM = {
  policy_id: "",
  full_name: "",
  relationship_to_insured: "Spouse",
  share_percentage: "100",
  is_primary: true,
  phone: "",
  email: "",
  user_id: "",
};

function Nominees() {
  const { user } = useAuth();
  const isStaff = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"].includes(user?.roleCode);
  const isClaimant = user?.roleCode === "CLAIMANT";

  const [nominees, setNominees] = useState([]);
  const [policies, setPolicies] = useState([]);
  const [claimantOptions, setClaimantOptions] = useState([]);
  const [claimantSearch, setClaimantSearch] = useState("");
  const [selectedNominee, setSelectedNominee] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(INITIAL_FORM);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    setError("");
    try {
      const requests = [
        apiFetch("/api/nominees"),
        apiFetch("/api/policies"),
      ];
      if (isStaff) {
        requests.push(apiFetch("/api/nominees/claimant-options"));
      }
      const [nomRows, polRows, claimantRows] = await Promise.all(requests);
      setNominees(nomRows);
      setPolicies(polRows);
      if (Array.isArray(claimantRows)) {
        setClaimantOptions(claimantRows);
      }
      if (!form.policy_id && polRows.length > 0) {
        setForm((p) => ({ ...p, policy_id: String(polRows[0].id) }));
      }
    } catch (err) {
      setError(err.message);
    }
  }, [form.policy_id, isStaff]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const policyMap = Object.fromEntries(policies.map((p) => [p.id, p]));
  const filteredClaimants = claimantOptions.filter((c) => {
    const q = claimantSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      (c.full_name || "").toLowerCase().includes(q) ||
      (c.email || "").toLowerCase().includes(q)
    );
  });
  const selectedClaimant = claimantOptions.find(
    (c) => String(c.id) === String(form.user_id)
  );

  async function handleAddNominee(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setSaving(true);
    try {
      const created = await apiFetch("/api/nominees", {
        method: "POST",
        body: JSON.stringify({
          policy_id: Number(form.policy_id),
          full_name: form.full_name.trim(),
          relationship_to_insured: form.relationship_to_insured,
          share_percentage: Number(form.share_percentage),
          is_primary: form.is_primary,
          phone: form.phone.trim() || null,
          email: form.email.trim() || null,
          user_id: form.user_id.trim() ? Number(form.user_id.trim()) : null,
        }),
      });
      setSuccess(
        `Added nominee ${created.full_name} (${created.share_percentage}% share)` +
          (selectedClaimant ? `, linked to ${selectedClaimant.email}.` : ".")
      );
      setForm({ ...INITIAL_FORM, policy_id: form.policy_id });
      setClaimantSearch("");
      setShowForm(false);
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">
            {isClaimant ? "CLAIMANT PORTAL / MY NOMINEES" : "MASTER DATA / NOMINEES"}
          </div>
          <h1>{isClaimant ? "My Nominees" : "Nominees"}</h1>
          <p className="sub">
            {isClaimant
              ? "Read-only view of your authorized nominee records and share allocations."
              : "View policy beneficiaries and share allocations (validated to not exceed 100% per policy)."}
          </p>
        </div>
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
            {showForm ? "Close Form" : "＋ Add Nominee"}
          </button>
        )}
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
        <form className="panel" style={{ marginBottom: 16 }} onSubmit={handleAddNominee}>
          <h2>Add Nominee</h2>
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="nomPolicy">Policy</label>
              <select
                id="nomPolicy"
                value={form.policy_id}
                onChange={(e) => setForm((p) => ({ ...p, policy_id: e.target.value }))}
                required
              >
                {policies.map((pol) => (
                  <option key={pol.id} value={pol.id}>
                    {pol.policy_number} — {pol.policyholder_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="nomFullName">Nominee Full Name</label>
              <input
                id="nomFullName"
                value={form.full_name}
                onChange={(e) => setForm((p) => ({ ...p, full_name: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="nomRel">Relationship</label>
              <select
                id="nomRel"
                value={form.relationship_to_insured}
                onChange={(e) =>
                  setForm((p) => ({ ...p, relationship_to_insured: e.target.value }))
                }
              >
                <option>Spouse</option>
                <option>Child</option>
                <option>Parent</option>
                <option>Sibling</option>
                <option>Other</option>
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="nomShare">Share Percentage (%)</label>
              <input
                id="nomShare"
                type="number"
                min="0.01"
                max="100"
                step="0.01"
                value={form.share_percentage}
                onChange={(e) => setForm((p) => ({ ...p, share_percentage: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="nomPhone">Phone (optional)</label>
              <input
                id="nomPhone"
                value={form.phone}
                onChange={(e) => setForm((p) => ({ ...p, phone: e.target.value }))}
              />
            </div>
            <div className="form-group">
              <label htmlFor="nomEmail">Email (optional)</label>
              <input
                id="nomEmail"
                type="email"
                value={form.email}
                onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))}
              />
            </div>
            <div className="form-group">
              <label htmlFor="nomClaimantSearch">Link to Registered Claimant (optional)</label>
              <input
                id="nomClaimantSearch"
                type="search"
                placeholder="Search claimant by name or email..."
                value={claimantSearch}
                onChange={(e) => setClaimantSearch(e.target.value)}
                style={{ marginBottom: 6 }}
              />
              <select
                id="nomClaimantSelect"
                value={form.user_id}
                onChange={(e) => setForm((p) => ({ ...p, user_id: e.target.value }))}
              >
                <option value="">No linked account (unregistered nominee)</option>
                {filteredClaimants.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.full_name} — {c.email}
                  </option>
                ))}
              </select>
              {claimantSearch.trim() && filteredClaimants.length === 0 && (
                <div className="small muted" style={{ marginTop: 4 }}>
                  No registered claimant accounts match &ldquo;{claimantSearch.trim()}&rdquo;.
                </div>
              )}
              {selectedClaimant && (
                <div className="small muted" style={{ marginTop: 4 }}>
                  Selected: <strong>{selectedClaimant.full_name}</strong> ({selectedClaimant.email})
                </div>
              )}
            </div>
            <div className="form-group" style={{ justifyContent: "center" }}>
              <label>
                <input
                  type="checkbox"
                  checked={form.is_primary}
                  onChange={(e) => setForm((p) => ({ ...p, is_primary: e.target.checked }))}
                />{" "}
                Primary Nominee
              </label>
            </div>
          </div>
          <div style={{ marginTop: 16, display: "flex", gap: 8 }}>
            <button type="submit" className="btn primary" disabled={saving}>
              {saving ? "Saving..." : "Save Nominee"}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                setShowForm(false);
                setClaimantSearch("");
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Policy Number</th>
                <th>Policyholder</th>
                <th>Nominee Name</th>
                <th>Relationship</th>
                <th>Share %</th>
                <th>Primary</th>
                {isStaff && <th>Email</th>}
                {isStaff && <th>Linked User ID</th>}
                <th />
              </tr>
            </thead>
            <tbody>
              {nominees.length === 0 ? (
                <tr>
                  <td colSpan={isStaff ? 9 : 7} className="muted">
                    No nominee records available yet.
                  </td>
                </tr>
              ) : (
                nominees.map((n) => (
                  <tr key={n.id}>
                    <td>{policyMap[n.policy_id]?.policy_number || n.policy_id}</td>
                    <td>{policyMap[n.policy_id]?.policyholder_name || "—"}</td>
                    <td>{n.full_name}</td>
                    <td>{n.relationship_to_insured}</td>
                    <td>{n.share_percentage}%</td>
                    <td>{n.is_primary ? "Yes" : "No"}</td>
                    {isStaff && <td>{n.email || "—"}</td>}
                    {isStaff && <td>{n.user_id ?? "—"}</td>}
                    <td>
                      <button
                        type="button"
                        className="btn"
                        onClick={() => setSelectedNominee(n)}
                      >
                        View Details
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {selectedNominee && (
        <section className="panel" style={{ marginTop: 16 }}>
          <div className="page-head">
            <h2>Nominee Record Details (Read-Only)</h2>
            <button
              type="button"
              className="btn"
              onClick={() => setSelectedNominee(null)}
            >
              Close
            </button>
          </div>
          <div className="table-wrap">
            <table>
              <tbody>
                <tr>
                  <th>Policy Number</th>
                  <td>
                    {policyMap[selectedNominee.policy_id]?.policy_number ||
                      selectedNominee.policy_id}
                  </td>
                </tr>
                <tr>
                  <th>Policyholder Name</th>
                  <td>
                    {policyMap[selectedNominee.policy_id]?.policyholder_name || "—"}
                  </td>
                </tr>
                <tr>
                  <th>Nominee Name</th>
                  <td>{selectedNominee.full_name}</td>
                </tr>
                <tr>
                  <th>Relationship</th>
                  <td>{selectedNominee.relationship_to_insured}</td>
                </tr>
                <tr>
                  <th>Nominee Share</th>
                  <td>{selectedNominee.share_percentage}%</td>
                </tr>
                <tr>
                  <th>Primary Nominee</th>
                  <td>{selectedNominee.is_primary ? "Yes" : "No"}</td>
                </tr>
                <tr>
                  <th>Registered Phone</th>
                  <td>{selectedNominee.phone || "—"}</td>
                </tr>
                <tr>
                  <th>Email</th>
                  <td>{selectedNominee.email || "—"}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

export default Nominees;
