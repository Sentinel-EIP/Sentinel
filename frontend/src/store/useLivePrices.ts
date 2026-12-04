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

export const useLivePrices = create<LivePricesState>((set, get) => ({
  prices: {},
  feed: "offline",
  watch: (symbols) => {
    if (feed === null) {
      feed = new LiveFeed({
        onPrice: (price) => {
          const current = get().prices[price.symbol];
          // Le dernier prix connu peut arriver juste apres un prix plus frais.
          if (current && current.ts > price.ts) return;
          set({ prices: { ...get().prices, [price.symbol]: price } });
        },
        onStatus: (status) => set({ feed: status }),
        // Session terminee : retour a l'ecran de connexion.
        onUnauthorized: () => useAuth.setState({ user: null }),
      });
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
