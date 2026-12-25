import { useState } from "react";

import { ApiError } from "../api/client";
import { useAuth } from "../store/useAuth";

export default function LogoutButton() {
  const logout = useAuth((s) => s.logout);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function click() {
    setFailure(null);
    setBusy(true);
    try {
      await logout();
    } catch (error) {
      // La reponse a pu se perdre apres la fermeture de la session : ne pas l'affirmer
      // ouverte. Un 429, lui, vient du proxy : l'API n'a rien recu.
      setFailure(
        error instanceof ApiError && error.status === 429
          ? `Votre session est encore ouverte. ${error.message}.`
          : "Deconnexion non confirmee, votre session est peut-etre encore ouverte. Reessayez.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {failure && (
        <span role="alert" style={{ color: "var(--field-invalid)" }}>
          {failure}
        </span>
      )}
      <button
        type="button"
        disabled={busy}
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
