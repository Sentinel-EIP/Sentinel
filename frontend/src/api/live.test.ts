import { act, cleanup, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAuth } from "../store/useAuth";
import { useLivePrice, useLivePrices } from "../store/useLivePrices";
import { mockApi } from "../test/mockApi";
import { LiveFeed, type LivePrice, liveUrl } from "./live";

// WebSocket factice : le test joue le serveur (open, message, close).
class FakeSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 3;
  static all: FakeSocket[] = [];

  readyState = FakeSocket.CONNECTING;
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;

  constructor(readonly url: string) {
    FakeSocket.all.push(this);
  }
  send(data: string) {
    this.sent.push(JSON.parse(data));
  }
  close(code = 1000) {
    this.serverClose(code);
  }
  // Cote serveur
  open() {
    this.readyState = FakeSocket.OPEN;
    this.onopen?.();
  }
  push(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  serverClose(code: number) {
    if (this.readyState === FakeSocket.CLOSED) return;
    this.readyState = FakeSocket.CLOSED;
    this.onclose?.({ code });
  }
}

const last = () => FakeSocket.all[FakeSocket.all.length - 1];
const price = (symbol: string, value: number, ts = "2026-12-03T18:00:00Z"): LivePrice => ({
  symbol,
  price: value,
  ts,
  source: "binance",
  open_24h: null,
});

beforeEach(() => {
  FakeSocket.all = [];
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeSocket);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("liveUrl", () => {
  it("derive l'adresse du WebSocket de celle de l'API", () => {
    expect(liveUrl("http://localhost:8000", "http://localhost:5173/")).toBe("ws://localhost:8000/ws/prices");
    expect(liveUrl("/api", "https://sentinel.example/tableau")).toBe("wss://sentinel.example/ws/prices");
  });
});

describe("LiveFeed", () => {
  const handlers = () => ({ onPrice: vi.fn(), onStatus: vi.fn(), onUnauthorized: vi.fn() });

  it("s'abonne a l'ouverture et transmet prix et etat", () => {
    const h = handlers();
    const feed = new LiveFeed(h, "ws://test/ws/prices");
    feed.subscribe(["BTCEUR"]); // avant l'ouverture : envoye a l'ouverture
    feed.start();
    feed.start(); // sans effet : deja demarre
    expect(FakeSocket.all).toHaveLength(1);
    last().open();
    expect(last().sent).toEqual([{ type: "subscribe", symbols: ["BTCEUR"] }]);

    feed.subscribe(["BTCEUR", "ETHEUR"]);
    feed.unsubscribe(["BTCEUR", "SOLEUR"]);
    expect(last().sent.slice(1)).toEqual([
      { type: "subscribe", symbols: ["ETHEUR"] },
      { type: "unsubscribe", symbols: ["BTCEUR"] },
    ]);

    last().push({ type: "status", feed: "live" });
    last().push({ type: "price", ...price("ETHEUR", 2000) });
    last().push({ type: "subscriptions", symbols: ["ETHEUR"] });
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    last().push({ type: "error", code: "unknown_symbol", message: "DOGEEUR" });
    last().onmessage?.({ data: "pas du json" });
    expect(h.onStatus).toHaveBeenCalledWith("live");
    expect(h.onPrice).toHaveBeenCalledWith(price("ETHEUR", 2000));
    expect(warn).toHaveBeenCalledOnce();
    feed.stop();
  });

  it("se reconnecte avec une attente croissante et renvoie les abonnements", () => {
    const h = handlers();
    const feed = new LiveFeed(h, "ws://test/ws/prices");
    feed.start();
    feed.subscribe(["BTCEUR"]);
    last().serverClose(1006);
    expect(h.onStatus).toHaveBeenLastCalledWith("offline");
    vi.advanceTimersByTime(1000);
    expect(FakeSocket.all).toHaveLength(2);
    last().serverClose(1006); // echec encore : 2 s cette fois
    vi.advanceTimersByTime(1999);
    expect(FakeSocket.all).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.all).toHaveLength(3);
    last().open();
    expect(last().sent).toEqual([{ type: "subscribe", symbols: ["BTCEUR"] }]);
    last().push({ type: "status", feed: "live" }); // remet l'attente a 1 s
    last().serverClose(1011);
    vi.advanceTimersByTime(1000);
    expect(FakeSocket.all).toHaveLength(4);
    feed.stop();
    vi.advanceTimersByTime(60000);
    expect(FakeSocket.all).toHaveLength(4);
  });

  it("s'arrete sans reconnexion quand la session est terminee", () => {
    const h = handlers();
    const feed = new LiveFeed(h, "ws://test/ws/prices");
    feed.start();
    last().serverClose(4401);
    vi.advanceTimersByTime(60000);
    expect(h.onUnauthorized).toHaveBeenCalledOnce();
    expect(FakeSocket.all).toHaveLength(1);
  });

  it("annule une reconnexion prevue quand on l'arrete", () => {
    const feed = new LiveFeed(handlers(), "ws://test/ws/prices");
    feed.start();
    last().serverClose(1006);
    feed.stop();
    vi.advanceTimersByTime(60000);
    expect(FakeSocket.all).toHaveLength(1);
  });
});

describe("useLivePrices", () => {
  beforeEach(() => useLivePrices.setState({ prices: {}, feedStatus: "offline" }));

  function Price({ symbol }: { symbol: string }) {
    const p = useLivePrice(symbol);
    return createElement("span", null, `${symbol} ${p?.price ?? "-"}`);
  }

  it("partage une connexion et garde le prix le plus recent", () => {
    const view = render(
      createElement("div", null, createElement(Price, { symbol: "BTCEUR" }), createElement(Price, { symbol: "BTCEUR" })),
    );
    expect(FakeSocket.all).toHaveLength(1);
    act(() => last().open());
    expect(last().sent).toEqual([{ type: "subscribe", symbols: ["BTCEUR"] }]);

    act(() => {
      last().push({ type: "status", feed: "live" });
      last().push({ type: "price", ...price("BTCEUR", 91000, "2026-12-03T18:00:02Z") });
      last().push({ type: "price", ...price("BTCEUR", 90000, "2026-12-03T18:00:01Z") }); // plus ancien
    });
    expect(screen.getAllByText("BTCEUR 91000")).toHaveLength(2);
    expect(useLivePrices.getState().feedStatus).toBe("live");

    view.unmount(); // plus aucun abonne : desabonnement puis fermeture
    expect(last().sent.at(-1)).toEqual({ type: "unsubscribe", symbols: ["BTCEUR"] });
    expect(last().readyState).toBe(FakeSocket.CLOSED);
    expect(useLivePrices.getState().feedStatus).toBe("offline");
  });

  it("garde le prix le plus recent d'une meme seconde", () => {
    const release = useLivePrices.getState().watch(["BTCEUR"]);
    last().push({ type: "price", ...price("BTCEUR", 90000, "2026-12-03T18:00:00Z") });
    last().push({ type: "price", ...price("BTCEUR", 91000, "2026-12-03T18:00:00.900000Z") });
    expect(useLivePrices.getState().prices.BTCEUR.price).toBe(91000);
    release();
  });

  it("n'affiche plus le prix d'un actif retire du suivi", () => {
    const release = useLivePrices.getState().watch(["BTCEUR", "ETHEUR"]);
    last().push({ type: "price", ...price("BTCEUR", 90000) });
    last().push({ type: "price", ...price("ETHEUR", 2000) });
    last().push({ type: "subscriptions", symbols: ["ETHEUR"] });
    expect(Object.keys(useLivePrices.getState().prices)).toEqual(["ETHEUR"]);
    release();
  });

  it("compte les abonnes par symbole", () => {
    const { watch } = useLivePrices.getState();
    const releaseA = watch(["BTCEUR", "ETHEUR"]);
    const releaseB = watch(["ETHEUR"]);
    act(() => last().open());
    releaseA();
    releaseA(); // un second appel ne compte pas
    expect(last().sent.at(-1)).toEqual({ type: "unsubscribe", symbols: ["BTCEUR"] });
    releaseB();
    expect(last().readyState).toBe(FakeSocket.CLOSED);
  });

  // 4401 : le cookie envoye avec le flux ne vaut plus. Le front verifie la
  // session (GET /users/me) avant de renvoyer vers la connexion : apres un
  // changement de mot de passe, le navigateur a deja un nouveau cookie.
  describe("session terminee (4401)", () => {
    const alice = { id: 1, email: "alice@example.com", is_admin: false };
    const refused = { error: { code: "unauthorized", message: "Authentification requise" } };
    const me = (status: number) =>
      mockApi({ "GET /users/me": () => ({ status, body: status === 200 ? alice : refused }) });
    // Verification asynchrone : horloge reelle, toutes ses promesses sont
    // reglees une tache plus tard.
    const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

    beforeEach(() => {
      vi.useRealTimers();
      useAuth.setState({ user: alice });
    });

    it("renvoie vers la connexion quand la session est terminee", async () => {
      me(401);
      const release = useLivePrices.getState().watch(["BTCEUR"]);
      last().serverClose(4401);
      await settle();
      expect(useAuth.getState().user).toBeNull();
      expect(FakeSocket.all).toHaveLength(1); // pas de reconnexion
      release();
    });

    it("ne dit plus « en direct » pendant la verification de la session", () => {
      vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {}))); // l'API ne repond pas
      const release = useLivePrices.getState().watch(["BTCEUR"]);
      last().push({ type: "status", feed: "live" });
      last().serverClose(4401);
      expect(useLivePrices.getState().feedStatus).toBe("offline");
      release();
    });

    it("rouvre le flux quand la session est encore valide (mot de passe change)", async () => {
      const fetchMock = me(200);
      const release = useLivePrices.getState().watch(["BTCEUR"]);
      last().open();
      last().push({ type: "status", feed: "live" });
      last().serverClose(4401); // flux ouvert avec l'ancien cookie
      await settle();
      expect(useAuth.getState().user).toEqual(alice);
      expect(FakeSocket.all).toHaveLength(2);
      last().open();
      expect(last().sent).toEqual([{ type: "subscribe", symbols: ["BTCEUR"] }]);
      // Flux accepte par le serveur : un 4401 plus tard est verifie a nouveau.
      last().push({ type: "status", feed: "live" });
      last().serverClose(4401);
      await settle();
      expect(FakeSocket.all).toHaveLength(3);
      expect(fetchMock).toHaveBeenCalledTimes(2);
      release();
    });

    it("ne boucle pas si le serveur refuse encore le flux rouvert", async () => {
      const fetchMock = me(200);
      const release = useLivePrices.getState().watch(["BTCEUR"]);
      last().serverClose(4401);
      await settle();
      expect(FakeSocket.all).toHaveLength(2);
      last().serverClose(4401); // refuse avant tout message du serveur
      await settle();
      expect(useAuth.getState().user).toBeNull();
      expect(FakeSocket.all).toHaveLength(2);
      expect(fetchMock).toHaveBeenCalledOnce();
      release();
    });

    it("ne rouvre pas le flux si plus personne ne le suit", async () => {
      me(200);
      const release = useLivePrices.getState().watch(["BTCEUR"]);
      last().serverClose(4401);
      release(); // pendant la verification
      await settle();
      expect(useAuth.getState().user).toEqual(alice);
      expect(FakeSocket.all).toHaveLength(1);
    });
  });
});
