import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { onAuthStateChanged, signOut } from "firebase/auth";
import { auth } from "../firebase";

const AuthContext = createContext(null);
const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

function getInitials(name, email) {
  if (name) {
    return name
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() || "")
      .join("");
  }
  return (email?.[0] || "U").toUpperCase();
}

async function fetchBackendProfile(fbUser) {
  const fallbackName = fbUser.displayName || fbUser.email || "User";
  let profile = {
    uid: fbUser.uid,
    email: fbUser.email,
    name: fallbackName,
    role: null,
    roleCode: null,
    initials: getInitials(fallbackName, fbUser.email),
  };

  try {
    const token = await fbUser.getIdToken();
    let res = await fetch(`${API_BASE}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    });

    // If an existing Firebase Auth account logs in via email/password for the
    // first time, sync it into PostgreSQL (backend always assigns CLAIMANT).
    if (res.status === 404 && fbUser.email) {
      const nameParts = (fbUser.displayName || "").trim().split(/\s+/).filter(Boolean);
      res = await fetch(`${API_BASE}/api/auth/register`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          email: fbUser.email,
          first_name: nameParts[0] || "",
          last_name: nameParts.slice(1).join(" ") || "",
          phone: "",
        }),
      });
    }

    if (res.ok) {
      const dbUser = await res.json();
      const fullName =
        dbUser.full_name ||
        [dbUser.first_name, dbUser.last_name].filter(Boolean).join(" ") ||
        fallbackName;

      profile = {
        uid: fbUser.uid,
        id: dbUser.id,
        email: dbUser.email || fbUser.email,
        name: fullName,
        role: dbUser.role_name || null,
        roleCode: dbUser.role_code || null,
        initials: getInitials(fullName, dbUser.email || fbUser.email),
      };
    }
  } catch {
    // Keep Firebase identity cleanly if backend is unreachable.
  }

  return profile;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    const fbUser = auth.currentUser;
    if (!fbUser) {
      setUser(null);
      return null;
    }
    const profile = await fetchBackendProfile(fbUser);
    setUser(profile);
    return profile;
  }, []);

  useEffect(() => {
    const unsubscribe = onAuthStateChanged(auth, async (fbUser) => {
      if (!fbUser) {
        setUser(null);
        setLoading(false);
        return;
      }

      const profile = await fetchBackendProfile(fbUser);
      setUser(profile);
      setLoading(false);
    });

    return unsubscribe;
  }, []);

  const logout = () => signOut(auth);

  return (
    <AuthContext.Provider value={{ user, loading, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
