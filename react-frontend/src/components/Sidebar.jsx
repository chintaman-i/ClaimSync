import { NavLink } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const menuItems = [
  { name: "Dashboard", path: "/dashboard", icon: "▦" },
  { name: "Claims", path: "/claims", icon: "▤" },
  { name: "Policyholders", path: "/policyholders", icon: "♙" },
  { name: "Policies", path: "/policies", icon: "▣" },
  { name: "Documents", path: "/documents", icon: "▧" },
  { name: "Follow-ups", path: "/followups", icon: "◷" },
  { name: "Reports", path: "/analytics", icon: "▥" },
  { name: "Audit Log", path: "/audit", icon: "≡" },
  { name: "Users", path: "/users", icon: "♧" },
  { name: "Settings", path: "/settings", icon: "⚙" },
];

function Sidebar() {
  const { user, loading } = useAuth();

  const displayName = loading
    ? "Loading..."
    : user?.name || user?.email || "Signed-in User";
  const displayRole = loading
    ? "Checking role..."
    : user?.role || "Role pending sync";

  return (
    <aside className="sidebar">
      <NavLink className="brand" to="/dashboard">
        <span className="brand-mark">C</span>
        <span className="brand-name">ClaimSync</span>
      </NavLink>

      <div className="nav-label">CLAIMS OPERATIONS</div>

      <nav className="nav">
        {menuItems.map((item) => (
          <NavLink
            key={item.path}
            to={item.path}
            className={({ isActive }) => (isActive ? "active" : "")}
          >
            <span className="ico">{item.icon}</span>
            <span>{item.name}</span>
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-user">
        <div className="avatar">{user?.initials || "?"}</div>
        <div>
          <strong>{displayName}</strong>
          <small>{displayRole}</small>
        </div>
      </div>
    </aside>
  );
}

export default Sidebar;