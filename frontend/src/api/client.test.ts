// Ce dont les ecrans du gilet ont besoin : modifier et supprimer, et lire pourquoi l'API refuse.
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockApi } from "../test/mockApi";
import { ApiError, apiFetch } from "./client";

const refusal = (path: string, method: "POST" | "PATCH" = "POST") =>
  apiFetch(path, { method, body: {} }).then(
    () => Promise.reject(new Error("la demande aurait du etre refusee")),
    (error: unknown) => error as ApiError,
  );

describe("apiFetch", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    ["PUT", "/risk/rules/max_daily_trades", { value: 5, mode: "block" }],
    ["PATCH", "/portfolio/positions/42", { stop_price: null }],
    ["DELETE", "/admin/invitations/3", undefined],
  ] as const)("%s : part avec sa methode, son corps et le cookie de session", async (method, path, body) => {
    const received = vi.fn(() => ({ status: 200, body: { done: true } }));
    const fetchMock = mockApi({ [`${method} ${path}`]: received });
    expect(await apiFetch(path, { method, body })).toEqual({ done: true });
    // null compte : dans un PATCH, il retire le stop, alors qu'un champ absent ne change rien.
    expect(received).toHaveBeenCalledWith(body);
    expect(fetchMock.mock.calls[0][1]?.credentials).toBe("include");
  });

  it("avertissement du gilet : l'ecran recoit les limites depassees, pour les montrer avant de confirmer", async () => {
    const violations = [{ kind: "max_risk_per_trade_pct", mode: "warn", limit: 1, value: 1.6, message: "Cette position risque 1,6 %" }];
    const error = { code: "risk_warning", message: "Position au-dela de vos limites", details: { decision: "warn", violations } };
    mockApi({ "POST /portfolio/positions": () => ({ status: 409, body: { error } }) });
    const refused = await refusal("/portfolio/positions");
    expect(refused).toBeInstanceOf(ApiError);
    expect(refused).toMatchObject({ status: 409, code: "risk_warning", details: { decision: "warn", violations } });
  });

  it("demande invalide : l'ecran sait quel champ est refuse", async () => {
    const details = [{ loc: ["body", "stop_price"], message: "Stop deja atteint", type: "out_of_bounds" }];
    const error = { code: "validation_error", message: "Requete invalide", details };
    mockApi({ "PATCH /portfolio/positions/42": () => ({ status: 422, body: { error } }) });
    expect((await refusal("/portfolio/positions/42", "PATCH")).details).toEqual(details);
  });

  it("erreur sans detail : details reste absent", async () => {
    mockApi({ "POST /portfolio/positions/42/close": () => ({ status: 409, body: { error: { code: "conflict", message: "Deja fermee" } } }) });
    expect((await refusal("/portfolio/positions/42/close")).details).toBeUndefined();
  });
});
