// Chemins imprevus autour de la session : coupure, reseau lent, second lien d'invitation.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { useAuth } from "./store/useAuth";
import { mockApi, type Route } from "./test/mockApi";

const alice = { id: 1, email: "alice@example.com", is_admin: false };
const healthy: Route = () => ({ status: 200, body: { status: "ok", checks: {} } });
const connected: Route = () => ({ status: 200, body: alice });
const ended: Route = () => ({ status: 401, body: { error: { code: "unauthorized", message: "Authentification requise" } } });
const offline: Route = () => {
  throw new TypeError("Failed to fetch");
};

const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

describe("session", () => {
  beforeEach(() => {
    useAuth.setState({ user: null, unverified: false });
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it.each([
    ["API coupee", offline],
    ["erreur du serveur", (() => ({ status: 503, body: null })) as Route],
  ])("ne dit jamais « deconnecte » si la session est encore ouverte : %s", async (_, logout) => {
    const routes: Record<string, Route> = { "GET /health/ready": healthy, "GET /users/me": connected, "POST /auth/logout": logout };
    mockApi(routes);
    render(<App />);
    await screen.findByText("alice@example.com");
    click("Deconnexion");
    expect((await screen.findByRole("alert")).textContent).toContain("encore ouverte");
    expect(screen.getByText("alice@example.com")).toBeTruthy();

    routes["POST /auth/logout"] = () => ({ status: 204, body: null });
    click("Deconnexion");
    expect(await screen.findByRole("button", { name: "Se connecter" })).toBeTruthy();
  });

  it("API coupee au chargement : le dit, et reprend la session quand elle revient", async () => {
    const routes: Record<string, Route> = { "GET /health/ready": healthy, "GET /users/me": offline };
    mockApi(routes);
    render(<App />);
    expect((await screen.findByRole("status")).textContent).toContain("n'a pas pu etre verifiee");
    routes["GET /users/me"] = connected;
    click("Verifier a nouveau");
    expect(await screen.findByText("alice@example.com")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("session terminee : la connexion, sans message de panne", async () => {
    const fetchMock = mockApi({ "GET /health/ready": healthy, "GET /users/me": ended });
    useAuth.setState({ user: alice });
    render(<App />);
    expect(await screen.findByRole("button", { name: "Se connecter" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalled();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("une verification lente n'efface pas une connexion faite entre-temps", async () => {
    const api = mockApi({ "GET /health/ready": healthy, "POST /auth/login": connected });
    let answer: (value: unknown) => void = () => undefined;
    const slow = new Promise((resolve) => (answer = resolve));
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => (url.endsWith("/users/me") ? slow : api(url, init)));
    render(<App />);
    type("Email", "alice@example.com");
    type("Mot de passe", "mot-de-passe-solide");
    click("Se connecter");
    await screen.findByText("alice@example.com");
    // Le 401 demande avant la connexion arrive apres elle.
    await act(async () => answer({ ok: false, status: 401, json: async () => ({}) }));
    expect(screen.getByText("alice@example.com")).toBeTruthy();
  });

  it("un second lien d'invitation colle dans le meme onglet remplace le premier", async () => {
    window.history.replaceState(null, "", "/inscription#lien-expire");
    const refused = { error: { code: "not_found", message: "Invitation invalide ou expiree" } };
    const api = mockApi({
      "GET /health/ready": healthy,
      "GET /users/me": ended,
      "POST /auth/register": (body) =>
        (body as { token: string }).token === "nouveau-lien" ? { status: 201, body: alice } : { status: 404, body: refused },
    });
    render(<App />);
    type("Mot de passe", "mot-de-passe-solide");
    click("Creer le compte");
    await screen.findByRole("alert");

    window.location.hash = "nouveau-lien";
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    click("Creer le compte");
    expect(await screen.findByText("alice@example.com")).toBeTruthy();
    expect(api).toHaveBeenCalled();
  });

  it("trop de tentatives : un message clair, pas un numero d'erreur", async () => {
    mockApi({ "GET /health/ready": healthy, "GET /users/me": ended, "POST /auth/login": () => ({ status: 429, body: null }) });
    render(<App />);
    type("Email", "alice@example.com");
    type("Mot de passe", "x");
    click("Se connecter");
    expect((await screen.findByRole("alert")).textContent).toBe("Trop de tentatives, reessayez dans une minute");
  });
});
