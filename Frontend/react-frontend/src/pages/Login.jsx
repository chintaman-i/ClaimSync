import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  signInWithEmailAndPassword,
  signInWithPopup,
  createUserWithEmailAndPassword,
  updateProfile,
  sendPasswordResetEmail,
  setPersistence,
  browserLocalPersistence,
  browserSessionPersistence,
} from "firebase/auth";
import { auth, googleProvider } from "../firebase";
import { useAuth } from "../context/AuthContext";
import "../styles.css";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

function Login() {
  const navigate = useNavigate();
  const { refreshUser } = useAuth(); // optional if you add it to AuthContext; safe to omit if not

  const [isRegister, setIsRegister] = useState(false);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function syncUserWithBackend(fbUser, extra = {}) {
    try {
      const token = await fbUser.getIdToken();
      await fetch(`${API_BASE}/api/auth/register`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          email: fbUser.email,
          first_name: extra.firstName ?? "",
          last_name: extra.lastName ?? "",
          phone: extra.phone ?? "",
        }),
      });
    } catch {
      // Backend sync endpoint can be wired later without blocking Firebase auth
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setInfo("");
    setSubmitting(true);

    try {
      await setPersistence(
        auth,
        rememberMe ? browserLocalPersistence : browserSessionPersistence
      );

      if (isRegister) {
        const cred = await createUserWithEmailAndPassword(auth, email, password);
        const fullName = [firstName, lastName].filter(Boolean).join(" ").trim();

        if (fullName) {
          await updateProfile(cred.user, { displayName: fullName });
        }

        await syncUserWithBackend(cred.user, { firstName, lastName, phone });
      } else {
        await signInWithEmailAndPassword(auth, email, password);
      }

      if (refreshUser) {
        await refreshUser();
      }
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleGoogleSignIn() {
    setError("");
    setInfo("");
    setSubmitting(true);

    try {
      const cred = await signInWithPopup(auth, googleProvider);
      const parts = (cred.user.displayName || "").trim().split(/\s+/);
      await syncUserWithBackend(cred.user, {
        firstName: parts[0] || "",
        lastName: parts.slice(1).join(" ") || "",
        phone: "",
      });

      if (refreshUser) {
        await refreshUser();
      }
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(err.message || "Google sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleResetPassword(e) {
    e.preventDefault();
    setError("");
    setInfo("");

    if (!email) {
      setError("Enter your work email first to reset your password.");
      return;
    }

    try {
      await sendPasswordResetEmail(auth, email);
      setInfo("Password reset email sent.");
    } catch (err) {
      setError(err.message || "Could not send reset email.");
    }
  }

  return (
    <div className="login-page">
      <section className="login-art">
        <div className="brand">
          <span className="brand-mark">C</span>
          <span>ClaimSync</span>
        </div>
        <div>
          <span className="badge blue">CLAIMS OPERATIONS PLATFORM</span>
          <h1>Clarity and confidence in every claim.</h1>
          <p>
            Manage life insurance claims, verify documents and keep every
            decision accountable with one intelligent workspace.
          </p>
        </div>
        <p className="footer-note">
          Secure workspace · AI-assisted document verification · Human-led
          decisions
        </p>
      </section>

      <section className="login-box">
        <div className="brand" style={{ padding: "0 0 24px", color: "#142b4a" }}>
          <span className="brand-mark">C</span>
          <span>ClaimSync</span>
        </div>

        <h1>{isRegister ? "Create account" : "Welcome back"}</h1>
        <p className="sub">
          {isRegister
            ? "Register your account to sync with ClaimSync."
            : "Sign in to your claims operations workspace."}
        </p>

        {error && (
          <div className="notice" style={{ marginTop: 12 }}>
            {error}
          </div>
        )}
        {info && (
          <div className="notice info" style={{ marginTop: 12 }}>
            {info}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          {isRegister && (
            <div className="form-grid" style={{ marginTop: 12 }}>
              <div className="form-group">
                <label>First name</label>
                <input
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                  required
                />
              </div>
              <div className="form-group">
                <label>Last name</label>
                <input
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                  required
                />
              </div>
              <div className="form-group full">
                <label>Phone</label>
                <input
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="Optional"
                />
              </div>
            </div>
          )}

          <div className="form-group">
            <label>Work email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@company.com"
              required
            />
          </div>

          <div className="form-group">
            <label>Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              required
            />
          </div>

          {!isRegister && (
            <div className="metric-row">
              <label>
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                />{" "}
                Remember me
              </label>
              <a
                href="#reset"
                onClick={handleResetPassword}
                style={{ color: "#2563eb" }}
              >
                Forgot password?
              </a>
            </div>
          )}

          <button
            type="submit"
            className="btn primary"
            disabled={submitting}
            style={{ width: "100%", marginTop: 12 }}
          >
            {submitting
              ? "Please wait..."
              : isRegister
                ? "Create Account"
                : "Sign In"}
          </button>

          <button
            type="button"
            className="btn"
            disabled={submitting}
            onClick={handleGoogleSignIn}
            style={{ width: "100%", marginTop: 10 }}
          >
            Continue with Google
          </button>
        </form>

        <div style={{ marginTop: 14, textAlign: "center" }}>
          <button
            type="button"
            className="btn ghost"
            onClick={() => {
              setIsRegister((prev) => !prev);
              setError("");
              setInfo("");
            }}
          >
            {isRegister
              ? "Already have an account? Sign in"
              : "New user? Register account"}
          </button>
        </div>

        <p className="footer-note">
          Authorized personnel only. Your activity may be monitored for security
          and audit purposes.
        </p>
      </section>
    </div>
  );
}

export default Login;