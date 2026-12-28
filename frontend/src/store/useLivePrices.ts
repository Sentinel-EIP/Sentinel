import { useEffect } from "react";
import { create } from "zustand";

import { type FeedStatus, LiveFeed, type LivePrice } from "../api/live";
import { useAuth } from "./useAuth";

// Une seule connexion WebSocket pour toute l'application, ouverte tant qu'un
// composant suit au moins un symbole. Chaque composant appelle watch() et rend
// ses symboles en se demontant (compteur par symbole).
interface LivePricesState {
  prices: Record<string, LivePrice>;
  feedStatus: FeedStatus;
  watch: (symbols: string[]) => () => void;
}

let feed: LiveFeed | null = null;
const watchers = new Map<string, number>();
// Vrai entre la reouverture du flux apres un 4401 et le premier etat envoye par
// le serveur : un nouveau 4401 entre-temps veut dire que la session est terminee.
let reopening = false;

// 4401 : la session du cookie envoye avec le flux est terminee. Apres un
// changement de mot de passe, le navigateur a deja un nouveau cookie (dans cet
// onglet comme dans les autres) : on verifie la session avant de renvoyer vers
// la connexion, et on rouvre le flux si elle est encore valide.
async function reopenIfSessionValid(current: LiveFeed): Promise<void> {
  if (reopening) {
    reopening = false;
    useAuth.getState().markSessionEnded();
    return;
  }
  await useAuth.getState().verifySession(); // user a null si la session est terminee
  if (useAuth.getState().user === null || feed !== current) return;
  reopening = true;
  current.start();
}

export const useLivePrices = create<LivePricesState>((set, get) => ({
  prices: {},
  feedStatus: "offline",
  watch: (symbols) => {
    if (feed === null) {
      const created: LiveFeed = new LiveFeed({
        onPrice: (price) => {
          const current = get().prices[price.symbol];
          // Le dernier prix connu peut arriver juste apres un prix plus frais.
          // Compare en dates : le texte « 18:00:00.9Z » passerait avant « 18:00:00Z ».
          if (current && Date.parse(current.ts) > Date.parse(price.ts)) return;
          set({ prices: { ...get().prices, [price.symbol]: price } });
        },
        onStatus: (status) => {
          if (status !== "offline") reopening = false; // le serveur a accepte le flux
          set({ feedStatus: status });
        },
        // Un actif retire du suivi n'aura plus de prix : garder le dernier le ferait passer
        // pour un prix en direct.
        onSubscriptions: (followed) => {
          const kept = Object.entries(get().prices).filter(([symbol]) => followed.includes(symbol));
          set({ prices: Object.fromEntries(kept) });
        },
        onUnauthorized: () => void reopenIfSessionValid(created),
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
        reopening = false;
        set({ feedStatus: "offline" });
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
