import { useEffect } from "react";

import HealthBadge from "./components/HealthBadge";
import LoginForm from "./components/LoginForm";
import LogoutButton from "./components/LogoutButton";
import SessionNotice from "./components/SessionNotice";
import { useAuth } from "./store/useAuth";

export default function App() {
  const { user, verifySession } = useAuth();

  useEffect(() => {
    void verifySession();
    // Retour sur l'onglet : la session a pu se terminer, ou changer de compte dans un autre.
    const check = () => {
      if (document.visibilityState === "visible") void verifySession();
    };
    document.addEventListener("visibilitychange", check);
    return () => document.removeEventListener("visibilitychange", check);
  }, [verifySession]);

  return (
    <div style={{ minHeight: "100vh", fontFamily: "var(--font-ui)" }}>
      <header
        style={{
          display: "flex",
          alignItems: "center",
          gap: "var(--space-4)",
          padding: "var(--space-3) var(--space-5)",
          borderBottom: "1px solid var(--border-subtle)",
          background: "var(--surface-raised)",
        }}
      >
        <strong style={{ letterSpacing: ".04em" }}>Sentinel</strong>
        <span style={{ flex: 1 }} />
        <HealthBadge />
        {user && (
          <>
            <span style={{ color: "var(--text-secondary)" }}>{user.email}</span>
            <LogoutButton />
          </>
        )}
      </header>
      <main style={{ padding: "var(--space-5)" }}>
        <SessionNotice />
        {user ? (
          <p style={{ color: "var(--text-secondary)" }}>Connecte en tant que {user.email}.</p>
        ) : (
          <LoginForm />
        )}
      </main>
    </div>
  );
}
