import { create } from "zustand";

import { API_URL } from "../api/client";

interface HealthState {
  status: string | null;
  checks: Record<string, string> | null;
  refresh: () => Promise<void>;
}

// Au-dessus du plus long controle de l'API : base, Redis et ML ont 3 s chacun.
const TIMEOUT_MS = 10_000;

// Une reponse lente ne remplace pas celle d'une demande plus recente.
let lastRequest = 0;

export const useHealth = create<HealthState>((set) => ({
  status: null,
  checks: null,
  refresh: async () => {
    const request = ++lastRequest;
    const show = (status: string, checks: HealthState["checks"]) => {
      if (request === lastRequest) set({ status, checks });
    };
    try {
      // 503 quand une dependance manque : le corps porte quand meme le detail.
      const res = await fetch(`${API_URL}/health/ready`, { signal: AbortSignal.timeout(TIMEOUT_MS) });
      const body = await res.json();
      // Une erreur 500 n'a pas de statut : la sonde n'a pas repondu.
      if (typeof body.status !== "string") throw new Error("reponse inattendue");
      show(body.status, body.checks);
    } catch {
      // Pas de statut inconnu affiche comme une erreur : c'est un etat "perime".
      show("hors ligne", null);
    }
  },
}));
