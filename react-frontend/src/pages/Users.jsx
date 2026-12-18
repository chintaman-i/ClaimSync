import { useMemo, useState } from "react";

function Users() {
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("All roles");

  // Replace with FastAPI response from GET /api/users
  const users = [];

  const filteredUsers = useMemo(() => {
    const q = search.trim().toLowerCase();

    return users.filter((member) => {
      const matchesQuery =
        !q ||
        member.name?.toLowerCase().includes(q) ||
        member.email?.toLowerCase().includes(q);
      const matchesRole =
        roleFilter === "All roles" || member.role === roleFilter;
      return matchesQuery && matchesRole;
    });
  }, [users, search, roleFilter]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">ADMINISTRATION / USERS</div>
          <h1>Users &amp; Roles</h1>
          <p className="sub">
            Manage staff accounts, RBAC roles, and Firebase/PostgreSQL sync
            status.
          </p>
        </div>
      </div>

      <div className="toolbar">
        <input
          className="field"
          placeholder="Search name or email..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="select"
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
        >
          <option>All roles</option>
          <option>Admin</option>
          <option>Claims Officer</option>
          <option>Reviewer</option>
        </select>
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Last Active</th>
              </tr>
            </thead>
            <tbody>
              {filteredUsers.length === 0 ? (
                <tr>
                  <td colSpan={5} className="muted">
                    No user accounts loaded yet.
                  </td>
                </tr>
              ) : (
                filteredUsers.map((member) => (
                  <tr key={member.id || member.email}>
                    <td>{member.name}</td>
                    <td>{member.email}</td>
                    <td>{member.role}</td>
                    <td>{member.status || "Active"}</td>
                    <td>{member.lastActive || "—"}</td>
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

export default Users;