import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

function Followups() {
  const { user } = useAuth();
  const isStaff = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"].includes(user?.roleCode);

  const [search, setSearch] = useState("");
  const [stateFilter, setStateFilter] = useState("All follow-ups");
  const [followups, setFollowups] = useState([]);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ claim_id: "", title: "", due_date: "", remarks: "" });
  const [saving, setSaving] = useState(false);

  const loadFollowups = useCallback(async () => {
    setError("");
    try {
      const rows = await apiFetch("/api/followups");
      setFollowups(rows);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadFollowups();
  }, [loadFollowups]);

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

  async function handleCreateFollowup(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setSaving(true);
    try {
      const created = await apiFetch("/api/followups", {
        method: "POST",
        body: JSON.stringify({
          claim_id: form.claim_id.trim(),
          title: form.title.trim(),
          due_date: form.due_date || null,
          remarks: form.remarks.trim() || null,
        }),
      });
      setSuccess(`Logged follow-up on ${created.claimId}.`);
      setForm({ claim_id: "", title: "", due_date: "", remarks: "" });
      setShowForm(false);
      await loadFollowups();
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
          <div className="crumb">CLAIMS OPERATIONS / FOLLOW-UPS</div>
          <h1>Follow-ups &amp; Pending Actions</h1>
          <p className="sub">
            Live missing-document requests, verification flags, and reviewer follow-ups
            derived from PostgreSQL records.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {isStaff && (
            <button
              type="button"
              className="btn primary"
              onClick={() => setShowForm((p) => !p)}
            >
              {showForm ? "Close Form" : "＋ Log Follow-up"}
            </button>
          )}
          <Link className="btn" to="/claims">
            View Claims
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
        <form className="panel" style={{ marginBottom: 16 }} onSubmit={handleCreateFollowup}>
          <h2>Request Additional Document / Follow-up</h2>
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="fuClaimId">Claim ID</label>
              <input
                id="fuClaimId"
                placeholder="e.g. CLM-2026-00002"
                value={form.claim_id}
                onChange={(e) => setForm((p) => ({ ...p, claim_id: e.target.value }))}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="fuDue">Due Date (optional)</label>
              <input
                id="fuDue"
                type="date"
                value={form.due_date}
                onChange={(e) => setForm((p) => ({ ...p, due_date: e.target.value }))}
              />
            </div>
            <div className="form-group full">
              <label htmlFor="fuTitle">Follow-up Title</label>
              <input
                id="fuTitle"
                placeholder="e.g. Upload Identity Proof and Bank Proof"
                value={form.title}
                onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
                required
              />
            </div>
            <div className="form-group full">
              <label htmlFor="fuRemarks">Remarks (optional)</label>
              <textarea
                id="fuRemarks"
                rows={2}
                value={form.remarks}
                onChange={(e) => setForm((p) => ({ ...p, remarks: e.target.value }))}
              />
            </div>
          </div>
          <div style={{ marginTop: 12 }}>
            <button type="submit" className="btn primary" disabled={saving}>
              {saving ? "Saving..." : "Save Follow-up"}
            </button>
          </div>
        </form>
      )}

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
                <th>Date / Due</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {filteredFollowups.length === 0 ? (
                <tr>
                  <td colSpan={5} className="muted">
                    No follow-ups pending right now.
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
                    <td>
                      <span className={item.status === "Open" ? "badge" : "badge blue"}>
                        {item.status}
                      </span>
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

export default Followups;
