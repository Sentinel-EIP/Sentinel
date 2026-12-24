import { useState } from "react";

import { useAuth } from "../store/useAuth";

export default function LogoutButton() {
  const logout = useAuth((s) => s.logout);
  const [failed, setFailed] = useState(false);

  async function click() {
    setFailed(false);
    try {
      await logout();
    } catch {
      setFailed(true);
    }
  }

  return (
    <>
      {failed && (
        <span role="alert" style={{ color: "var(--field-invalid)" }}>
          Deconnexion impossible, votre session est encore ouverte. Reessayez.
        </span>
      )}
      <button
        type="button"
        onClick={() => void click()}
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
  );
}
