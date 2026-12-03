import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { useAuth } from "./store/useAuth";
import { useHealth } from "./store/useHealth";
import { mockApi, type Route } from "./test/mockApi";

const healthy: Route = () => ({ status: 200, body: { status: "ok", checks: { database: "ok", ml: "ok" } } });
const alice = { id: 1, email: "alice@example.com", is_admin: false };

describe("App", () => {
  // Les stores zustand sont des singletons de module : on repart d'un etat vierge.
  beforeEach(() => {
    useHealth.setState({ status: null, checks: null });
    useAuth.setState({ user: null });
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("affiche le statut renvoye par /health/ready", async () => {
    mockApi({ "GET /health/ready": healthy });
    render(<App />);
    expect(await screen.findByText("ok")).toBeTruthy();
  });

  it("affiche hors ligne quand l'API est injoignable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<App />);
    expect(await screen.findByText("hors ligne")).toBeTruthy();
  });

  it("reprend la session du cookie au chargement", async () => {
    mockApi({ "GET /health/ready": healthy, "GET /users/me": () => ({ status: 200, body: alice }) });
    render(<App />);
    expect(await screen.findByText("alice@example.com")).toBeTruthy();
  });

  it("connecte l'utilisateur par email puis le deconnecte", async () => {
    const fetchMock = mockApi({
      "GET /health/ready": healthy,
      "POST /auth/login": () => ({ status: 200, body: alice }),
      "POST /auth/logout": () => ({ status: 204, body: null }),
    });
    render(<App />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "alice@example.com" } });
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "mot-de-passe-solide" } });
    fireEvent.click(screen.getByRole("button", { name: "Se connecter" }));
    expect(await screen.findByText("alice@example.com")).toBeTruthy();
    // Le cookie de session part avec chaque requete ; aucun jeton cote JavaScript.
    const auth = fetchMock.mock.calls.filter(([url]) => new URL(url).pathname.startsWith("/auth/"));
    for (const [, init] of auth) expect(init?.credentials).toBe("include");

    fireEvent.click(screen.getByRole("button", { name: "Deconnexion" }));
    expect(await screen.findByRole("button", { name: "Se connecter" })).toBeTruthy();
  });

  it("affiche l'erreur du backend sans la colorer en rouge", async () => {
    mockApi({
      "GET /health/ready": healthy,
      "POST /auth/login": () => ({ status: 401, body: { error: { code: "unauthorized", message: "Identifiants invalides" } } }),
    });
    render(<App />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "alice@example.com" } });
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "mauvais" } });
    fireEvent.click(screen.getByRole("button", { name: "Se connecter" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Identifiants invalides");
    expect(alert.getAttribute("style")).toContain("--field-invalid");
  });

  it("cree le compte depuis un lien d'invitation", async () => {
    window.history.replaceState(null, "", "/inscription#jeton-invitation");
    const fetchMock = mockApi({
      "GET /health/ready": healthy,
      "POST /auth/register": () => ({ status: 201, body: { ...alice, email: "bob@example.com" } }),
    });
    render(<App />);
    expect(screen.queryByLabelText("Email")).toBeNull();
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "mot-de-passe-solide" } });
    fireEvent.click(screen.getByRole("button", { name: "Creer le compte" }));
    expect(await screen.findByText("bob@example.com")).toBeTruthy();
    const register = fetchMock.mock.calls.find(([url]) => new URL(url).pathname === "/auth/register");
    expect(JSON.parse(String(register?.[1]?.body))).toEqual({ token: "jeton-invitation", password: "mot-de-passe-solide" });
    expect(window.location.pathname + window.location.hash).toBe("/");
  });

  it("sans invitation, aucune inscription libre", async () => {
    mockApi({ "GET /health/ready": healthy });
    render(<App />);
    expect(screen.queryByRole("button", { name: "Creer le compte" })).toBeNull();
  });

  it("signale une API injoignable a la connexion", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "alice@example.com" } });
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Se connecter" }));
    expect((await screen.findByRole("alert")).textContent).toBe("API injoignable");
  });
});
