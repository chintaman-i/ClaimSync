import { NavLink } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const menuItems = [
  { name: "Dashboard", path: "/dashboard", icon: "▦", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER", "CLAIMANT"] },
  { name: "Claims", path: "/claims", icon: "▤", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER", "CLAIMANT"] },
  { name: "Review Queue", path: "/review-queue", icon: "◩", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"] },
  { name: "Verification", path: "/verification", icon: "✓", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"] },
  { name: "Policyholders", path: "/policyholders", icon: "♙", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"] },
  { name: "Policies", path: "/policies", icon: "▣", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER", "CLAIMANT"] },
  { name: "Register Policy", path: "/policies/register", icon: "＋", roles: ["CLAIMANT"] },
  { name: "Nominees", path: "/nominees", icon: "◎", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER", "CLAIMANT"] },
  { name: "Documents", path: "/documents", icon: "▧", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER", "CLAIMANT"] },
  { name: "Follow-ups", path: "/followups", icon: "◷", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER", "CLAIMANT"] },
  { name: "Reports", path: "/analytics", icon: "▥", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"] },
  { name: "Audit Log", path: "/audit", icon: "≡", roles: ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"] },
  { name: "Users", path: "/users", icon: "♧", roles: ["ADMIN"] },
  { name: "Settings", path: "/settings", icon: "⚙", roles: ["ADMIN"] },
];

function Sidebar() {
  const { user, loading } = useAuth();
  const roleCode = user?.roleCode || "CLAIMANT";

  const displayName = loading
    ? "Loading..."
    : user?.name || user?.email || "Signed-in User";
  const displayRole = loading
    ? "Checking role..."
    : user?.role || "Role pending sync";

  const visibleItems = menuItems
    .filter((item) => item.roles.includes(roleCode))
    .map((item) => {
      if (roleCode === "CLAIMANT" && item.path === "/policies") {
        return { ...item, name: "My Policies" };
      }
      if (roleCode === "CLAIMANT" && item.path === "/nominees") {
        return { ...item, name: "My Nominees" };
      }
      return item;
    });

  return (
    <aside className="sidebar">
      <NavLink className="brand" to="/dashboard">
        <span className="brand-mark">C</span>
        <span className="brand-name">ClaimSync</span>
      </NavLink>

      <div className="nav-label">CLAIMS OPERATIONS</div>

      <nav className="nav">
        {visibleItems.map((item) => (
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
