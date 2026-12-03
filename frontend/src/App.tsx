import { useEffect } from "react";

import HealthBadge from "./components/HealthBadge";
import LoginForm from "./components/LoginForm";
import { useAuth } from "./store/useAuth";

export default function App() {
  const { user, restore, logout } = useAuth();

  useEffect(() => {
    void restore();
  }, [restore]);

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
            <button
              type="button"
              onClick={() => void logout()}
              style={{
                minHeight: "var(--touch-target-min)",
                background: "transparent",
                color: "var(--text-secondary)",
                border: "1px solid var(--border-strong)",
                borderRadius: "var(--radius-sm)",
                padding: "0 var(--space-3)",
                font: "inherit",
                cursor: "pointer",
              }}
            >
              Deconnexion
            </button>
          </>
        )}
      </header>
      <main style={{ padding: "var(--space-5)" }}>
        {user ? (
          <p style={{ color: "var(--text-secondary)" }}>Connecte en tant que {user.email}.</p>
        ) : (
          <LoginForm />
        )}
      </main>
    </div>
  );
}
