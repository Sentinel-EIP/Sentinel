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
  sessionUnverified: boolean;
  verifySession: () => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  register: (invitationToken: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  // Le serveur a dit que la session est terminee (flux de prix ferme en 4401).
  markSessionEnded: () => void;
}

// Une verification de session lente ne doit pas effacer une connexion faite entre-temps :
// chaque connexion ou deconnexion perime les verifications deja parties.
let userChanges = 0;

export const useAuth = create<AuthState>((set, get) => {
  const changeUser = (user: User | null) => {
    userChanges += 1;
    set({ user, sessionUnverified: false });
  };
  return {
    user: null,
    sessionUnverified: false,
    verifySession: async () => {
      const changesAtStart = userChanges;
      try {
        const user = await apiFetch<User>("/users/me");
        if (changesAtStart === userChanges) set({ user, sessionUnverified: false });
      } catch (error) {
        if (changesAtStart !== userChanges) return;
        // Seule une 401 dit que la session est terminee. Coupure, panne ou trop de
        // requetes : on garde l'utilisateur affiche.
        if (error instanceof ApiError && error.status === 401) {
          set({ user: null, sessionUnverified: false });
        } else {
          set({ sessionUnverified: true });
        }
      }
    },
    login: async (email, password) => {
      try {
        changeUser(await apiFetch<User>("/auth/login", { method: "POST", body: { email, password } }));
      } catch (error) {
        // L'API repond de nouveau : « Sentinel ne repond pas » serait devenu faux.
        if (get().sessionUnverified && error instanceof ApiError && error.status === 401) void get().verifySession();
        throw error;
      }
    },
    register: async (token, password) => {
      changeUser(await apiFetch<User>("/auth/register", { method: "POST", body: { token, password } }));
    },
    // Leve une ApiError si l'API n'a pas ferme la session : le cookie est httpOnly,
    // le navigateur ne peut pas l'effacer seul. Afficher « deconnecte » serait faux.
    logout: async () => {
      await apiFetch("/auth/logout", { method: "POST" });
      changeUser(null);
    },
    markSessionEnded: () => changeUser(null),
  };
});
