// Deux verifications de la session qui se croisent : la premiere partie repond en dernier.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { useAuth } from "./store/useAuth";
import { mockApi, type Route } from "./test/mockApi";

const alice = { id: 1, email: "alice@example.com", is_admin: false };
const bob = { id: 2, email: "bob@example.com", is_admin: false };
const healthy: Route = () => ({ status: 200, body: { status: "ok", checks: {} } });
const connected = (user: unknown) => ({ ok: true, status: 200, json: async () => user });
const ended = { ok: false, status: 401, json: async () => ({ error: { code: "unauthorized", message: "" } }) };

interface Pending {
  answer: (response: unknown) => void;
  fail: (error: Error) => void;
}

// Le chargement de la page, puis un retour sur l'onglet, sans attendre la premiere reponse.
async function twoChecks(): Promise<[Pending, Pending]> {
  const api = mockApi({ "GET /health/ready": healthy });
  const pending: Pending[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
    url.endsWith("/users/me")
      ? new Promise((answer, fail) => pending.push({ answer, fail }))
      : api(url, init),
  );
  render(<App />);
  await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
  expect(pending).toHaveLength(2);
  return [pending[0], pending[1]];
}

describe("verifications qui se croisent", () => {
  beforeEach(() => {
    useAuth.setState({ user: null, sessionUnverified: false });
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("deconnectee dans un autre onglet : alice ne reapparait pas", async () => {
    useAuth.setState({ user: alice });
    const [first, second] = await twoChecks();
    await act(async () => second.answer(ended));
    await act(async () => first.answer(connected(alice)));
    expect(screen.queryByText("alice@example.com")).toBeNull();
  });

  it("bob connecte dans un autre onglet : jamais alice avec la session de bob", async () => {
    useAuth.setState({ user: alice });
    const [first, second] = await twoChecks();
    await act(async () => second.answer(connected(bob)));
    await act(async () => first.answer(connected(alice)));
    expect(screen.getByText("bob@example.com")).toBeTruthy();
  });

  it("une 401 en retard ne deconnecte pas l'affichage", async () => {
    const [first, second] = await twoChecks();
    await act(async () => second.answer(connected(alice)));
    await act(async () => first.answer(ended));
    expect(screen.getByText("alice@example.com")).toBeTruthy();
  });

  it("une coupure en retard ne fait pas croire a une panne", async () => {
    const [first, second] = await twoChecks();
    await act(async () => second.answer(ended));
    await act(async () => first.fail(new TypeError("Failed to fetch")));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("la derniere echoue, la premiere repond : c'est la seule reponse, elle compte", async () => {
    const [first, second] = await twoChecks();
    await act(async () => second.fail(new TypeError("Failed to fetch")));
    expect(screen.getByRole("status")).toBeTruthy();
    await act(async () => first.answer(connected(alice)));
    expect(screen.getByText("alice@example.com")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("l'API revient pendant une inscription refusee : plus de message de panne", async () => {
    window.history.replaceState(null, "", "/inscription#jeton-perime");
    const routes: Record<string, Route> = {
      "GET /health/ready": healthy,
      "GET /users/me": () => {
        throw new TypeError("Failed to fetch");
      },
      "POST /auth/register": () => ({ status: 404, body: { error: { code: "not_found", message: "Invitation invalide" } } }),
    };
    mockApi(routes);
    render(<App />);
    await screen.findByRole("status");
    routes["GET /users/me"] = () => ({ status: 401, body: null });
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "mot-de-passe-solide" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Creer le compte" })));
    expect((await screen.findByRole("alert")).textContent).toContain("Invitation invalide");
    expect(screen.queryByRole("status")).toBeNull();
  });
});
