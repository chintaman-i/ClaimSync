import { useMemo, useState } from "react";

function AuditLog() {
  const [search, setSearch] = useState("");
  const [dateFilter, setDateFilter] = useState("");

  // Replace with FastAPI response from GET /api/audit-logs
  const logs = [];

  const filteredLogs = useMemo(() => {
    const q = search.trim().toLowerCase();

    return logs.filter((entry) => {
      const matchesQuery =
        !q ||
        entry.actor?.toLowerCase().includes(q) ||
        entry.action?.toLowerCase().includes(q) ||
        entry.target?.toLowerCase().includes(q);
      const matchesDate = !dateFilter || entry.dateIso === dateFilter;
      return matchesQuery && matchesDate;
    });
  }, [logs, search, dateFilter]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">ADMINISTRATION / AUDIT LOG</div>
          <h1>Audit Log</h1>
          <p className="sub">
            Immutable trail of claim edits, status changes, document uploads,
            and sign-ins.
          </p>
        </div>
      </div>

      <div className="toolbar">
        <input
          className="field"
          placeholder="Search actor, action, or claim ID..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <input
          className="field"
          type="date"
          value={dateFilter}
          onChange={(e) => setDateFilter(e.target.value)}
        />
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Actor</th>
                <th>Action</th>
                <th>Target</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {filteredLogs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="muted">
                    No audit entries available yet.
                  </td>
                </tr>
              ) : (
                filteredLogs.map((entry) => (
                  <tr key={entry.id}>
                    <td>{entry.timestamp}</td>
                    <td>{entry.actor}</td>
                    <td>{entry.action}</td>
                    <td>{entry.target}</td>
                    <td>{entry.details || "—"}</td>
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

export default AuditLog;