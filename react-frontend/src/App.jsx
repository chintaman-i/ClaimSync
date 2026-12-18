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
import Followups from "./pages/Followups";
import Analytics from "./pages/Analytics";
import AuditLog from "./pages/AuditLog";
import Users from "./pages/Users";
import Settings from "./pages/Settings";

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return null;
  }

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return children;
}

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
            <Route path="/review-queue" element={<ReviewQueue />} />
            <Route path="/verification" element={<Verification />} />
            <Route path="/policyholders" element={<Policyholders />} />
            <Route path="/policies" element={<Policies />} />
            <Route path="/followups" element={<Followups />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/audit" element={<AuditLog />} />
            <Route path="/users" element={<Users />} />
            <Route path="/settings" element={<Settings />} />
          </Route>

          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;