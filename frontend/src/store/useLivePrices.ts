import { useEffect } from "react";
import { create } from "zustand";

import { type FeedStatus, LiveFeed, type LivePrice } from "../api/live";
import { useAuth } from "./useAuth";

// Une seule connexion WebSocket pour toute l'application, ouverte tant qu'un
// composant suit au moins un symbole. Chaque composant appelle watch() et rend
// ses symboles en se demontant (compteur par symbole).
interface LivePricesState {
  prices: Record<string, LivePrice>;
  feed: FeedStatus;
  watch: (symbols: string[]) => () => void;
}

let feed: LiveFeed | null = null;
const watchers = new Map<string, number>();
// Vrai entre la reouverture du flux apres un 4401 et le premier etat envoye par
// le serveur : un nouveau 4401 entre-temps veut dire que la session est terminee.
let reopened = false;

// 4401 : la session du cookie envoye avec le flux est terminee. Apres un
// changement de mot de passe, le navigateur a deja un nouveau cookie (dans cet
// onglet comme dans les autres) : on verifie la session avant de renvoyer vers
// la connexion, et on rouvre le flux si elle est encore valide.
async function sessionEnded(current: LiveFeed): Promise<void> {
  if (reopened) {
    reopened = false;
    useAuth.getState().sessionEnded();
    return;
  }
  await useAuth.getState().restore(); // user a null si la session est terminee
  if (useAuth.getState().user === null || feed !== current) return;
  reopened = true;
  current.start();
}

export const useLivePrices = create<LivePricesState>((set, get) => ({
  prices: {},
  feed: "offline",
  watch: (symbols) => {
    if (feed === null) {
      const created: LiveFeed = new LiveFeed({
        onPrice: (price) => {
          const current = get().prices[price.symbol];
          // Le dernier prix connu peut arriver juste apres un prix plus frais.
          if (current && current.ts > price.ts) return;
          set({ prices: { ...get().prices, [price.symbol]: price } });
        },
        onStatus: (status) => {
          if (status !== "offline") reopened = false; // le serveur a accepte le flux
          set({ feed: status });
        },
        onUnauthorized: () => void sessionEnded(created),
      });
      feed = created;
      feed.start();
    }
    const added = symbols.filter((s) => {
      const count = watchers.get(s) ?? 0;
      watchers.set(s, count + 1);
      return count === 0;
    });
    feed.subscribe(added);

    let released = false;
    return () => {
      if (released) return;
      released = true;
      const removed = symbols.filter((s) => {
        const count = (watchers.get(s) ?? 1) - 1;
        if (count > 0) watchers.set(s, count);
        else watchers.delete(s);
        return count <= 0;
      });
      feed?.unsubscribe(removed);
      if (watchers.size === 0) {
        feed?.stop();
        feed = null;
        reopened = false;
        set({ feed: "offline" });
      }
    };
  },
}));

// Dernier prix d'un symbole, mis a jour en direct ; undefined tant qu'aucun
// prix n'est arrive.
export function useLivePrice(symbol: string): LivePrice | undefined {
  const watch = useLivePrices((s) => s.watch);
  useEffect(() => watch([symbol]), [watch, symbol]);
  return useLivePrices((s) => s.prices[symbol]);
}
