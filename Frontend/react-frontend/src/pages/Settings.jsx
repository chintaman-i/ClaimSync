import { useEffect, useState } from "react";
import { apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

function Settings() {
  const { user } = useAuth();
  const [ocrThreshold, setOcrThreshold] = useState("75");
  const [autoFollowupDays, setAutoFollowupDays] = useState("7");
  const [savedNotice, setSavedNotice] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetch("/api/settings")
      .then((data) => {
        if (!active) return;
        if (data.ocr_confidence_threshold != null) {
          setOcrThreshold(String(data.ocr_confidence_threshold));
        }
        if (data.auto_followup_days != null) {
          setAutoFollowupDays(String(data.auto_followup_days));
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSave(e) {
    e.preventDefault();
    setSavedNotice("");
    setError("");
    setSaving(true);
    try {
      const res = await apiFetch("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          ocr_confidence_threshold: Number(ocrThreshold),
          auto_followup_days: Number(autoFollowupDays),
        }),
      });
      setSavedNotice(
        res.message || "Preferences saved for the current server session."
      );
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
          <div className="crumb">ADMINISTRATION / SETTINGS</div>
          <h1>System Settings</h1>
          <p className="sub">
            Configure OCR thresholds, follow-up rules, and inspect your active
            session.
          </p>
        </div>
      </div>

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}
      {savedNotice && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {savedNotice}
        </div>
      )}

      <div className="grid two-col">
        <form className="panel" onSubmit={handleSave}>
          <h2>Claims &amp; OCR Rules</h2>
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="ocrThreshold">OCR Confidence Threshold (%)</label>
              <input
                id="ocrThreshold"
                type="number"
                min="0"
                max="100"
                value={ocrThreshold}
                onChange={(e) => {
                  setSavedNotice("");
                  setOcrThreshold(e.target.value);
                }}
              />
            </div>
            <div className="form-group">
              <label htmlFor="autoFollowupDays">
                Follow-up Reminder (Days)
              </label>
              <input
                id="autoFollowupDays"
                type="number"
                min="1"
                max="90"
                value={autoFollowupDays}
                onChange={(e) => {
                  setSavedNotice("");
                  setAutoFollowupDays(e.target.value);
                }}
              />
            </div>
          </div>
          <div style={{ marginTop: 16 }}>
            <button type="submit" className="btn primary" disabled={saving}>
              {saving ? "Saving..." : "Save Preferences"}
            </button>
          </div>
        </form>

        <section className="panel">
          <h2>Active Session</h2>
          <div className="table-wrap">
            <table>
              <tbody>
                <tr>
                  <th>Name</th>
                  <td>{user?.name || "—"}</td>
                </tr>
                <tr>
                  <th>Email</th>
                  <td>{user?.email || "—"}</td>
                </tr>
                <tr>
                  <th>Role</th>
                  <td>{user?.role || "Pending sync"}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}

export default Settings;