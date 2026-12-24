import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

function Topbar() {
  const navigate = useNavigate();
  const { user, loading, logout } = useAuth();

  const displayName = loading
    ? "Loading..."
    : user?.name || user?.email || "Guest";
  const displayRole = loading
    ? "Checking role..."
    : user?.role || "Role pending sync";

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <header className="topbar">
      <input
        className="search-global"
        placeholder="⌕  Search claims, policies or documents"
      />

      <div className="top-actions">
        <span title="Help">?</span>
        <Link to="/followups" title="Pending Follow-ups & Notifications" style={{ textDecoration: "none", color: "inherit" }}>
          ♧
        </Link>

        <div className="top-user">
          <div className="avatar">{user?.initials || "?"}</div>
          <div className="user-text">
            <strong>{displayName}</strong>
            <small>{displayRole}</small>
          </div>
        </div>

        {user && (
          <button type="button" className="btn ghost" onClick={handleLogout}>
            Sign out
          </button>
        )}
      </div>
    </header>
  );
}

export default Topbar;
