import { createContext, useContext, useEffect, useState } from "react";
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

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const unsubscribe = onAuthStateChanged(auth, async (fbUser) => {
      if (!fbUser) {
        setUser(null);
        setLoading(false);
        return;
      }

      const fallbackName = fbUser.displayName || fbUser.email || "User";
      let profile = {
        uid: fbUser.uid,
        email: fbUser.email,
        name: fallbackName,
        role: null,
        initials: getInitials(fallbackName, fbUser.email),
      };

      try {
        const token = await fbUser.getIdToken();
        const res = await fetch(`${API_BASE}/api/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        });

        if (res.ok) {
          const dbUser = await res.json();
          const fullName =
            dbUser.full_name ||
            [dbUser.first_name, dbUser.last_name].filter(Boolean).join(" ") ||
            fallbackName;

          profile = {
            uid: fbUser.uid,
            email: dbUser.email || fbUser.email,
            name: fullName,
            role: dbUser.role_name || null,
            initials: getInitials(fullName, dbUser.email || fbUser.email),
          };
        }
      } catch {
        // Backend /api/auth/me isn't wired yet; keep Firebase identity cleanly.
      }

      setUser(profile);
      setLoading(false);
    });

    return unsubscribe;
  }, []);

  const logout = () => signOut(auth);

  return (
    <AuthContext.Provider value={{ user, loading, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);