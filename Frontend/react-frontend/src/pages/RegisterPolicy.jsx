import { useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api";

function RegisterPolicy() {
  const [form, setForm] = useState({
    link_type: "POLICYHOLDER",
    policy_number: "",
    policyholder_name: "",
    date_of_birth: "",
    phone: "",
    nominee_name: "",
    nominee_phone: "",
    nominee_date_of_birth: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [linkedResult, setLinkedResult] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setLinkedResult(null);
    setSubmitting(true);
    try {
      const res = await apiFetch("/api/policies/link", {
        method: "POST",
        body: JSON.stringify({
          link_type: form.link_type,
          policy_number: form.policy_number.trim(),
          policyholder_name: form.policyholder_name.trim(),
          date_of_birth: form.date_of_birth,
          phone: form.phone.trim(),
          ...(form.link_type === "NOMINEE"
            ? {
                nominee_name: form.nominee_name.trim() || null,
                nominee_phone: form.nominee_phone.trim() || null,
                nominee_date_of_birth: form.nominee_date_of_birth || null,
              }
            : {}),
        }),
      });
      setSuccess(res.message);
      setLinkedResult(res);
      setForm((prev) => ({
        link_type: prev.link_type,
        policy_number: "",
        policyholder_name: "",
        date_of_birth: "",
        phone: "",
        nominee_name: "",
        nominee_phone: "",
        nominee_date_of_birth: "",
      }));
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMANT PORTAL / REGISTER POLICY</div>
          <h1>Register / Link Existing Policy</h1>
          <p className="sub">
            Verify your identity details against an existing life insurance policy in
            ClaimSync to link it as Policyholder or Registered Nominee.
          </p>
        </div>
        <Link className="btn" to="/policies">
          View My Policies
        </Link>
      </div>

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}
      {success && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {success}{" "}
          <Link to="/policies" style={{ color: "#2563eb", marginLeft: 8 }}>
            My Policies
          </Link>{" "}
          ·{" "}
          <Link to="/nominees" style={{ color: "#2563eb" }}>
            My Nominees
          </Link>{" "}
          ·{" "}
          <Link to="/claims/new" style={{ color: "#2563eb" }}>
            Register Claim
          </Link>
        </div>
      )}

      <form className="panel" onSubmit={handleSubmit}>
        <h2>Verify Policy Details</h2>
        <p className="small muted" style={{ marginBottom: 16 }}>
          All policy identity fields must match PostgreSQL records before linking. Claimants
          cannot create arbitrary policies or modify policyholder ownership.
        </p>

        <div className="form-grid">
          <div className="form-group full">
            <label htmlFor="linkType">Link Relationship</label>
            <select
              id="linkType"
              value={form.link_type}
              onChange={(e) => setForm((p) => ({ ...p, link_type: e.target.value }))}
            >
              <option value="POLICYHOLDER">Policyholder (policy owner)</option>
              <option value="NOMINEE">Registered Nominee (beneficiary)</option>
            </select>
          </div>
          <div className="form-group">
            <label htmlFor="linkPolicyNumber">Policy Number</label>
            <input
              id="linkPolicyNumber"
              placeholder="e.g. LIC-DEMO-2026-001"
              value={form.policy_number}
              onChange={(e) => setForm((p) => ({ ...p, policy_number: e.target.value }))}
              required
            />
          </div>
          <div className="form-group">
            <label htmlFor="linkHolderName">Policyholder Name</label>
            <input
              id="linkHolderName"
              placeholder="Full name as on policy"
              value={form.policyholder_name}
              onChange={(e) => setForm((p) => ({ ...p, policyholder_name: e.target.value }))}
              required
            />
          </div>
          <div className="form-group">
            <label htmlFor="linkDob">Policyholder Date of Birth</label>
            <input
              id="linkDob"
              type="date"
              value={form.date_of_birth}
              onChange={(e) => setForm((p) => ({ ...p, date_of_birth: e.target.value }))}
              required
            />
          </div>
          <div className="form-group">
            <label htmlFor="linkPhone">Policyholder Registered Mobile Number</label>
            <input
              id="linkPhone"
              placeholder="e.g. 9000000101"
              value={form.phone}
              onChange={(e) => setForm((p) => ({ ...p, phone: e.target.value }))}
              required
            />
          </div>

          {form.link_type === "NOMINEE" && (
            <>
              <div className="form-group">
                <label htmlFor="linkNomineeName">Your Registered Nominee Name</label>
                <input
                  id="linkNomineeName"
                  placeholder="Full name on nominee record"
                  value={form.nominee_name}
                  onChange={(e) => setForm((p) => ({ ...p, nominee_name: e.target.value }))}
                  required
                />
              </div>
              <div className="form-group">
                <label htmlFor="linkNomineePhone">Nominee Mobile (if on record)</label>
                <input
                  id="linkNomineePhone"
                  placeholder="Optional for disambiguation"
                  value={form.nominee_phone}
                  onChange={(e) => setForm((p) => ({ ...p, nominee_phone: e.target.value }))}
                />
              </div>
              <div className="form-group">
                <label htmlFor="linkNomineeDob">Nominee Date of Birth (optional)</label>
                <input
                  id="linkNomineeDob"
                  type="date"
                  value={form.nominee_date_of_birth}
                  onChange={(e) =>
                    setForm((p) => ({ ...p, nominee_date_of_birth: e.target.value }))
                  }
                />
              </div>
            </>
          )}
        </div>

        <div style={{ marginTop: 16, display: "flex", gap: 8 }}>
          <button type="submit" className="btn primary" disabled={submitting}>
            {submitting ? "Verifying..." : "Verify & Link Policy"}
          </button>
          <Link className="btn" to="/policies">
            Cancel
          </Link>
        </div>
      </form>

      {linkedResult?.policy && (
        <section className="panel" style={{ marginTop: 16 }}>
          <h2>Linked Policy Summary</h2>
          <div className="table-wrap">
            <table>
              <tbody>
                <tr>
                  <th>Verified Relationship</th>
                  <td>
                    <span className="badge blue">
                      {linkedResult.relationship === "NOMINEE"
                        ? "Registered Nominee"
                        : "Policyholder"}
                    </span>
                  </td>
                </tr>
                <tr>
                  <th>Policy Number</th>
                  <td>{linkedResult.policy.policy_number}</td>
                </tr>
                <tr>
                  <th>Plan Name</th>
                  <td>{linkedResult.policy.plan_name}</td>
                </tr>
                <tr>
                  <th>Policyholder</th>
                  <td>{linkedResult.policy.policyholder_name}</td>
                </tr>
                <tr>
                  <th>Sum Assured</th>
                  <td>{linkedResult.policy.sum_assured}</td>
                </tr>
                <tr>
                  <th>Status</th>
                  <td>{linkedResult.policy.status}</td>
                </tr>
                {linkedResult.nominee && (
                  <>
                    <tr>
                      <th>Linked Nominee</th>
                      <td>
                        {linkedResult.nominee.full_name} (
                        {linkedResult.nominee.relationship_to_insured})
                      </td>
                    </tr>
                    <tr>
                      <th>Nominee Share</th>
                      <td>{linkedResult.nominee.share_percentage}%</td>
                    </tr>
                  </>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

export default RegisterPolicy;
