import { create } from "zustand";

import { ApiError, apiFetch } from "../api/client";

// La session vit dans un cookie httpOnly gere par l'API : rien n'est stocke
// cote navigateur. Au chargement, /users/me dit si la session est encore valide.
interface User {
  id: number;
  email: string;
  is_admin: boolean;
}

interface AuthState {
  user: User | null;
  // La session n'a pas pu etre verifiee (API injoignable) : ni connecte, ni deconnecte.
  unverified: boolean;
  restore: () => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  register: (invitationToken: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  // Le serveur a dit que la session est terminee (flux de prix ferme en 4401).
  sessionEnded: () => void;
}

// Une verification de session lente ne doit pas effacer une connexion faite entre-temps :
// chaque connexion ou deconnexion perime les verifications deja parties.
let changes = 0;

export const useAuth = create<AuthState>((set, get) => {
  const connect = (user: User | null) => {
    changes += 1;
    set({ user, unverified: false });
  };
  return {
    user: null,
    unverified: false,
    restore: async () => {
      const started = changes;
      try {
        const user = await apiFetch<User>("/users/me");
        if (started === changes) set({ user, unverified: false });
      } catch (error) {
        if (started !== changes) return;
        // Seule une 401 dit que la session est terminee. Coupure, panne ou trop de
        // requetes : on garde l'utilisateur affiche.
        if (error instanceof ApiError && error.status === 401) {
          set({ user: null, unverified: false });
        } else {
          set({ unverified: true });
        }
      }
    },
    login: async (email, password) => {
      try {
        connect(await apiFetch<User>("/auth/login", { method: "POST", body: { email, password } }));
      } catch (error) {
        // L'API repond de nouveau : « Sentinel ne repond pas » serait devenu faux.
        if (get().unverified && error instanceof ApiError && error.status === 401) void get().restore();
        throw error;
      }
    },
    register: async (token, password) => {
      connect(await apiFetch<User>("/auth/register", { method: "POST", body: { token, password } }));
    },
    // Leve une ApiError si l'API n'a pas ferme la session : le cookie est httpOnly,
    // le navigateur ne peut pas l'effacer seul. Afficher « deconnecte » serait faux.
    logout: async () => {
      await apiFetch("/auth/logout", { method: "POST" });
      connect(null);
    },
    sessionEnded: () => connect(null),
  };
});
