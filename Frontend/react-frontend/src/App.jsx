import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  useLocation,
} from "react-router-dom";

import { AuthProvider, useAuth } from "./context/AuthContext";
import DashboardLayout from "./components/DashboardLayout";

import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Claims from "./pages/Claims";
import ClaimNew from "./pages/ClaimNew";
import ClaimDetails from "./pages/ClaimDetails";
import Documents from "./pages/Documents";
import Completeness from "./pages/Completeness";
import ReviewQueue from "./pages/ReviewQueue";
import Verification from "./pages/Verification";
import Policyholders from "./pages/Policyholders";
import Policies from "./pages/Policies";
import RegisterPolicy from "./pages/RegisterPolicy";
import Nominees from "./pages/Nominees";
import Followups from "./pages/Followups";
import Analytics from "./pages/Analytics";
import AuditLog from "./pages/AuditLog";
import Users from "./pages/Users";
import Settings from "./pages/Settings";

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return null;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  return children;
}

function RoleRoute({ allowed, title, children }) {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  if (!allowed.includes(user.roleCode)) {
    return (
      <section className="panel">
        <h1>Access Denied</h1>
        <p className="sub">
          {title} is restricted to authorized roles. Your current role is{" "}
          <strong>{user.role || "Unassigned"}</strong>.
        </p>
      </section>
    );
  }
  return children;
}

const STAFF_ROLES = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"];

function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Navigate to="/login" replace />} />
          <Route path="/login" element={<Login />} />

          <Route
            element={
              <ProtectedRoute>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/claims" element={<Claims />} />
            <Route path="/claims/new" element={<ClaimNew />} />
            <Route path="/claims/:claimId" element={<ClaimDetails />} />
            <Route path="/documents" element={<Documents />} />
            <Route path="/completeness" element={<Completeness />} />
            <Route
              path="/review-queue"
              element={
                <RoleRoute allowed={STAFF_ROLES} title="Review Queue">
                  <ReviewQueue />
                </RoleRoute>
              }
            />
            <Route
              path="/verification"
              element={
                <RoleRoute allowed={STAFF_ROLES} title="Verification">
                  <Verification />
                </RoleRoute>
              }
            />
            <Route
              path="/policyholders"
              element={
                <RoleRoute allowed={STAFF_ROLES} title="Policyholders">
                  <Policyholders />
                </RoleRoute>
              }
            />
            <Route path="/policies" element={<Policies />} />
            <Route
              path="/policies/register"
              element={
                <RoleRoute allowed={["CLAIMANT"]} title="Register Policy">
                  <RegisterPolicy />
                </RoleRoute>
              }
            />
            <Route path="/nominees" element={<Nominees />} />
            <Route path="/followups" element={<Followups />} />
            <Route
              path="/analytics"
              element={
                <RoleRoute allowed={STAFF_ROLES} title="Reports & Analytics">
                  <Analytics />
                </RoleRoute>
              }
            />
            <Route
              path="/audit"
              element={
                <RoleRoute allowed={STAFF_ROLES} title="Audit Log">
                  <AuditLog />
                </RoleRoute>
              }
            />
            <Route
              path="/users"
              element={
                <RoleRoute allowed={["ADMIN"]} title="User Management">
                  <Users />
                </RoleRoute>
              }
            />
            <Route
              path="/settings"
              element={
                <RoleRoute allowed={["ADMIN"]} title="System Settings">
                  <Settings />
                </RoleRoute>
              }
            />
          </Route>

          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
