// Chemins imprevus autour de la session : coupure, reseau lent, second lien d'invitation.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "./api/client";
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
    useAuth.setState({ user: null, sessionUnverified: false });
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

  it("reponse illisible a la deconnexion : ne dit pas « deconnecte »", async () => {
    const api = mockApi({ "GET /health/ready": healthy, "GET /users/me": connected });
    const html = { ok: true, status: 200, json: async () => Promise.reject(new SyntaxError("<html>")) };
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => (url.endsWith("/auth/logout") ? html : api(url, init)));
    render(<App />);
    await screen.findByText("alice@example.com");
    click("Deconnexion");
    expect((await screen.findByRole("alert")).textContent).toContain("peut-etre encore ouverte");
    expect(screen.getByText("alice@example.com")).toBeTruthy();
  });

  it("deconnexion : trop de tentatives, dit d'attendre ; un seul envoi par double clic", async () => {
    const logout = vi.fn(() => ({ status: 429, body: null }));
    mockApi({ "GET /health/ready": healthy, "GET /users/me": connected, "POST /auth/logout": logout });
    render(<App />);
    await screen.findByText("alice@example.com");
    click("Deconnexion");
    click("Deconnexion");
    expect((await screen.findByRole("alert")).textContent).toContain("reessayez dans une minute");
    expect(logout).toHaveBeenCalledTimes(1);
  });

  it("une verification lente ne reaffiche pas un trader deconnecte entre-temps", async () => {
    const api = mockApi({ "GET /health/ready": healthy, "POST /auth/logout": () => ({ status: 204, body: null }) });
    let answer: (value: unknown) => void = () => undefined;
    const slow = new Promise((resolve) => (answer = resolve));
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => (url.endsWith("/users/me") ? slow : api(url, init)));
    useAuth.setState({ user: alice });
    render(<App />);
    click("Deconnexion");
    await screen.findByRole("button", { name: "Se connecter" });
    await act(async () => answer({ ok: true, status: 200, json: async () => alice }));
    expect(screen.queryByText("alice@example.com")).toBeNull();
  });

  it("retour sur l'onglet : une panne garde le trader affiche, un autre compte le remplace", async () => {
    const routes: Record<string, Route> = { "GET /health/ready": healthy, "GET /users/me": connected };
    mockApi(routes);
    render(<App />);
    await screen.findByText("alice@example.com");
    const back = () => act(async () => void document.dispatchEvent(new Event("visibilitychange")));

    routes["GET /users/me"] = offline;
    await back();
    expect(useAuth.getState().sessionUnverified).toBe(true);
    expect(screen.getByText("alice@example.com")).toBeTruthy();

    // Bob s'est connecte dans un autre onglet : le cookie est maintenant le sien.
    routes["GET /users/me"] = () => ({ status: 200, body: { ...alice, id: 2, email: "bob@example.com" } });
    await back();
    expect(await screen.findByText("bob@example.com")).toBeTruthy();
    expect(screen.queryByText("alice@example.com")).toBeNull();

    routes["GET /users/me"] = ended;
    await back();
    expect(await screen.findByRole("button", { name: "Se connecter" })).toBeTruthy();
  });

  it("session terminee pendant l'usage : une route refusee renvoie vers la connexion", async () => {
    const routes: Record<string, Route> = { "GET /health/ready": healthy, "GET /users/me": connected, "GET /portfolio/account": ended };
    mockApi(routes);
    render(<App />);
    await screen.findByText("alice@example.com");
    routes["GET /users/me"] = ended;
    await act(async () => void (await apiFetch("/portfolio/account").catch(() => undefined)));
    expect(await screen.findByRole("button", { name: "Se connecter" })).toBeTruthy();
    expect(screen.queryByText("alice@example.com")).toBeNull();
  });

  it("401 en retard, d'avant une reconnexion : le trader reste connecte", async () => {
    mockApi({ "GET /health/ready": healthy, "GET /users/me": connected, "GET /portfolio/account": ended });
    render(<App />);
    await screen.findByText("alice@example.com");
    await act(async () => void (await apiFetch("/portfolio/account").catch(() => undefined)));
    expect(screen.getByText("alice@example.com")).toBeTruthy();
  });

  it("mot de passe faux, ou page de connexion : la 401 ne relance aucune verification", async () => {
    const check = vi.fn(ended);
    const wrong: Route = () => ({ status: 401, body: { error: { code: "unauthorized", message: "Identifiants invalides" } } });
    mockApi({ "GET /health/ready": healthy, "GET /users/me": check, "POST /auth/login": wrong });
    render(<App />);
    type("Email", "alice@example.com");
    type("Mot de passe", "x");
    click("Se connecter");
    await screen.findByRole("alert");
    expect(check).toHaveBeenCalledTimes(1); // celle du chargement de la page
  });

  it("session refusee par le flux de prix : la connexion, sans message de panne", () => {
    useAuth.setState({ user: alice, sessionUnverified: true });
    useAuth.getState().markSessionEnded();
    expect(useAuth.getState()).toMatchObject({ user: null, sessionUnverified: false });
  });

  it("l'API revient, mot de passe faux : plus de message de panne", async () => {
    const wrong: Route = () => ({ status: 401, body: { error: { code: "unauthorized", message: "Identifiants invalides" } } });
    const routes: Record<string, Route> = { "GET /health/ready": healthy, "GET /users/me": offline, "POST /auth/login": wrong };
    mockApi(routes);
    render(<App />);
    await screen.findByRole("status");
    routes["GET /users/me"] = ended;
    type("Email", "alice@example.com");
    type("Mot de passe", "x");
    click("Se connecter");
    expect((await screen.findByRole("alert")).textContent).toBe("Identifiants invalides");
    await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  });

  it("l'erreur de l'ancien lien ne s'affiche pas sous le nouveau", async () => {
    window.history.replaceState(null, "", "/inscription#ancien-lien");
    const api = mockApi({ "GET /health/ready": healthy, "GET /users/me": ended });
    let answer: (value: unknown) => void = () => undefined;
    const slow = new Promise((resolve) => (answer = resolve));
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => (url.endsWith("/auth/register") ? slow : api(url, init)));
    render(<App />);
    type("Mot de passe", "mot-de-passe-solide");
    click("Creer le compte");
    const changed = new Promise((resolve) => window.addEventListener("hashchange", resolve, { once: true }));
    window.location.hash = "nouveau-lien";
    await act(async () => void (await changed));
    const refused = { error: { code: "not_found", message: "Invitation invalide ou expiree" } };
    await act(async () => answer({ ok: false, status: 404, json: async () => refused }));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("compte deja cree avec ce lien : on peut passer a la connexion", async () => {
    window.history.replaceState(null, "", "/inscription#lien-utilise");
    const exists = { error: { code: "conflict", message: "Un compte existe deja pour cet email" } };
    mockApi({
      "GET /health/ready": healthy,
      "GET /users/me": ended,
      "POST /auth/register": () => ({ status: 409, body: exists }),
      "POST /auth/login": connected,
    });
    render(<App />);
    type("Mot de passe", "mot-de-passe-solide");
    click("Creer le compte");
    await screen.findByRole("alert");
    click("J'ai deja un compte");
    expect(window.location.pathname + window.location.hash).toBe("/");
    expect(screen.queryByRole("alert")).toBeNull();
    type("Email", "alice@example.com");
    type("Mot de passe", "mot-de-passe-solide");
    click("Se connecter");
    expect(await screen.findByText("alice@example.com")).toBeTruthy();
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
