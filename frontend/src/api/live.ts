// Prix en direct : WebSocket /ws/prices de l'API (protocole complet dans
// backend/app/api/routes/live.py). Le cookie de session part avec la poignee de
// main, comme pour fetch. Coupure : reconnexion apres 1 s, puis attente doublee
// jusqu'a 30 s ; les abonnements sont renvoyes a chaque connexion. Fermeture
// 4401 (session absente ou terminee) : plus de reconnexion ; onUnauthorized
// decide (store useLivePrices : verifier la session, puis start() ou connexion).
import { API_URL } from "./client";

export interface LivePrice {
  symbol: string;
  price: number;
  ts: string; // ISO 8601, UTC
  source: string;
  open_24h: number | null;
}

// live : prix a jour ; unavailable : l'API repond mais le flux du fournisseur
// est coupe ; offline : l'API est injoignable (reconnexion en cours).
export type FeedStatus = "live" | "unavailable" | "offline";

export interface LiveHandlers {
  onPrice: (price: LivePrice) => void;
  onStatus: (status: FeedStatus) => void;
  onUnauthorized: () => void;
  // Les symboles suivis, apres chaque demande ou quand un actif est retire du suivi.
  onSubscriptions?: (symbols: string[]) => void;
}

export const CLOSE_UNAUTHORIZED = 4401;
const RETRY_MIN_MS = 1000;
const RETRY_MAX_MS = 30000;

// Dev : API sur http://localhost:8000 -> ws://localhost:8000/ws/prices.
// Prod : API sur /api (meme origine) -> wss://<site>/ws/prices (hors /api).
export function liveUrl(apiUrl: string = API_URL, base: string = window.location.href): string {
  const url = new URL(apiUrl, base);
  return `${url.protocol === "https:" ? "wss:" : "ws:"}//${url.host}/ws/prices`;
}

type Message =
  | ({ type: "price" } & LivePrice)
  | { type: "status"; feed: "live" | "unavailable" }
  | { type: "subscriptions"; symbols: string[] }
  | { type: "error"; code: string; message: string };

export class LiveFeed {
  private socket: WebSocket | null = null;
  private readonly symbols = new Set<string>();
  private retryDelayMs = RETRY_MIN_MS;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private stopped = true;

  constructor(
    private readonly handlers: LiveHandlers,
    private readonly url: string = liveUrl(),
  ) {}

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.retryTimer !== null) clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.socket?.close(1000);
    this.socket = null;
  }

  subscribe(symbols: string[]): void {
    const added = symbols.filter((s) => !this.symbols.has(s));
    added.forEach((s) => this.symbols.add(s));
    if (added.length) this.send({ type: "subscribe", symbols: added });
  }

  unsubscribe(symbols: string[]): void {
    const removed = symbols.filter((s) => this.symbols.delete(s));
    if (removed.length) this.send({ type: "unsubscribe", symbols: removed });
  }

  private send(message: object): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message));
  }

  private connect(): void {
    const socket = new WebSocket(this.url);
    this.socket = socket;
    socket.onopen = () => {
      if (this.symbols.size) this.send({ type: "subscribe", symbols: [...this.symbols] });
    };
    socket.onmessage = (event: MessageEvent<string>) => {
      this.retryDelayMs = RETRY_MIN_MS; // connexion reellement etablie
      let message: Message;
      try {
        message = JSON.parse(event.data);
      } catch {
        return;
      }
      if (message.type === "price") {
        const { symbol, price, ts, source, open_24h } = message;
        this.handlers.onPrice({ symbol, price, ts, source, open_24h });
      } else if (message.type === "status") {
        this.handlers.onStatus(message.feed);
      } else if (message.type === "subscriptions") {
        this.handlers.onSubscriptions?.(message.symbols);
      } else if (message.type === "error") {
        console.warn(`Prix en direct : ${message.code} (${message.message})`);
      }
    };
    socket.onclose = (event: CloseEvent) => {
      if (this.socket !== socket) return; // ancienne connexion, deja remplacee
      this.socket = null;
      if (this.stopped) return;
      if (event.code === CLOSE_UNAUTHORIZED) {
        this.stopped = true;
        this.handlers.onStatus("offline"); // plus de prix pendant la verification de la session
        this.handlers.onUnauthorized();
        return;
      }
      this.handlers.onStatus("offline");
      this.retryTimer = setTimeout(() => {
        this.retryTimer = null;
        this.connect();
      }, this.retryDelayMs);
      this.retryDelayMs = Math.min(this.retryDelayMs * 2, RETRY_MAX_MS);
    };
  }
}
