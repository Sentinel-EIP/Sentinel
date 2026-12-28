import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useHealth } from "./useHealth";

const answer = (status: string) => ({ json: async () => ({ status, checks: { database: "ok" } }) });

describe("etat de l'API", () => {
  beforeEach(() => useHealth.setState({ status: "ok", checks: null }));
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("passe hors ligne quand l'API ne repond plus du tout", async () => {
    // Une vraie requete s'arrete quand son signal expire : on le joue ici.
    const expired = new AbortController();
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(expired.signal);
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise((_resolve, reject) => init?.signal?.addEventListener("abort", () => reject(new Error("delai")))),
      ),
    );
    const pending = useHealth.getState().refresh();
    expired.abort();
    await pending;
    expect(timeout).toHaveBeenCalledOnce();
    expect(useHealth.getState().status).toBe("hors ligne");
    timeout.mockRestore();
  });

  it("ignore une reponse lente, depassee par une plus recente", async () => {
    let slow: (value: unknown) => void = () => {};
    const fetchMock = vi.fn();
    fetchMock.mockReturnValueOnce(new Promise((resolve) => (slow = resolve)));
    fetchMock.mockResolvedValueOnce(answer("degraded"));
    vi.stubGlobal("fetch", fetchMock);
    const first = useHealth.getState().refresh();
    await useHealth.getState().refresh();
    slow(answer("ok"));
    await first;
    expect(useHealth.getState().status).toBe("degraded");
  });

  it("n'affiche pas un chargement sans fin sur une erreur imprevue", async () => {
    const error = { error: { code: "internal_error", message: "Erreur interne" } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ json: async () => error }));
    await useHealth.getState().refresh();
    expect(useHealth.getState().status).toBe("hors ligne");
  });
});
