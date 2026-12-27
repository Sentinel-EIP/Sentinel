import { useAuth } from "../store/useAuth";

// L'API n'a pas repondu au chargement : la session est peut-etre encore valide.
export default function SessionNotice() {
  const { user, sessionUnverified, verifySession } = useAuth();
  if (user || !sessionUnverified) return null;

  return (
    <p role="status" style={{ color: "var(--text-secondary)", textAlign: "center" }}>
      Votre session n'a pas pu etre verifiee : Sentinel ne repond pas.{" "}
      <button
        type="button"
        onClick={() => void verifySession()}
        style={{
          minHeight: "var(--touch-target-min)",
          background: "transparent",
          color: "var(--text-primary)",
          border: "1px solid var(--border-strong)",
          borderRadius: "var(--radius-sm)",
          padding: "0 var(--space-3)",
          font: "inherit",
          cursor: "pointer",
        }}
      >
        Verifier a nouveau
      </button>
    </p>
  );
}
