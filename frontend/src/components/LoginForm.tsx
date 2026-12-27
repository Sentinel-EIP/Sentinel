import { type FormEvent, useEffect, useState } from "react";

import { ApiError } from "../api/client";
import { useAuth } from "../store/useAuth";

const field = {
  display: "block",
  width: "100%",
  minHeight: "var(--touch-target-min)",
  marginTop: "var(--space-1)",
  padding: "0 var(--space-3)",
  background: "var(--field-bg)",
  border: "1px solid var(--field-border)",
  borderRadius: "var(--radius-sm)",
  color: "var(--text-primary)",
  font: "inherit",
} as const;

// Lien d'invitation : /inscription#<jeton>. Le jeton est dans le fragment (#),
// que le navigateur n'envoie jamais au serveur.
function readInvitationToken(): string | null {
  return window.location.pathname === "/inscription" && window.location.hash.length > 1
    ? window.location.hash.slice(1)
    : null;
}

export default function LoginForm() {
  const { login, register } = useAuth();
  const [invitationToken, setInvitationToken] = useState(readInvitationToken);
  const mode = invitationToken ? "register" : "login";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Un nouveau lien colle dans le meme onglet ne change que le fragment : la page
  // ne se recharge pas, il faut relire le jeton.
  useEffect(() => {
    const reread = () => {
      setInvitationToken(readInvitationToken());
      setError(null);
    };
    window.addEventListener("hashchange", reread);
    return () => window.removeEventListener("hashchange", reread);
  }, []);

  // Compte deja cree avec ce lien (reponse perdue, lien rouvert) : sans ce bouton, il
  // faudrait modifier l'adresse a la main pour se connecter.
  function switchToLogin() {
    window.history.replaceState(null, "", "/");
    setInvitationToken(null);
    setPassword("");
    setError(null);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (invitationToken) {
        await register(invitationToken, password);
        window.history.replaceState(null, "", "/");
      } else {
        await login(email, password);
      }
    } catch (err) {
      // Reponse a un lien remplace entre-temps : elle ne dit rien du nouveau.
      if (invitationToken === readInvitationToken()) setError(err instanceof ApiError ? err.message : "Erreur inattendue");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      aria-label={mode === "login" ? "Connexion" : "Inscription"}
      style={{
        maxWidth: 360,
        margin: "var(--space-6) auto",
        padding: "var(--space-5)",
        background: "var(--surface-raised)",
        border: "1px solid var(--border-subtle)",
        borderRadius: "var(--radius-lg)",
      }}
    >
      <h1 style={{ marginTop: 0 }}>Sentinel</h1>
      {mode === "login" && (
        <label style={{ display: "block", color: "var(--text-secondary)" }}>
          Email
          <input
            style={field}
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="username"
            required
          />
        </label>
      )}
      <label style={{ display: "block", marginTop: "var(--space-3)", color: "var(--text-secondary)" }}>
        Mot de passe
        <input
          style={field}
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          minLength={mode === "register" ? 12 : undefined}
          required
        />
      </label>
      {error && (
        <p role="alert" style={{ color: "var(--field-invalid)" }}>
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={busy}
        style={{
          width: "100%",
          minHeight: "var(--touch-target-min)",
          marginTop: "var(--space-4)",
          background: "var(--accent)",
          color: "var(--accent-ink)",
          border: "none",
          borderRadius: "var(--radius-sm)",
          font: "inherit",
          fontWeight: 600,
          cursor: "pointer",
        }}
      >
        {mode === "login" ? "Se connecter" : "Creer le compte"}
      </button>
      {mode === "register" && (
        <button
          type="button"
          onClick={switchToLogin}
          style={{
            width: "100%",
            minHeight: "var(--touch-target-min)",
            marginTop: "var(--space-2)",
            background: "transparent",
            color: "var(--text-secondary)",
            border: "none",
            font: "inherit",
            cursor: "pointer",
          }}
        >
          J'ai deja un compte
        </button>
      )}
    </form>
  );
}
