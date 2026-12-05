import { create } from "zustand";

import { apiFetch } from "../api/client";

// La session vit dans un cookie httpOnly gere par l'API : rien n'est stocke
// cote navigateur. Au chargement, /users/me dit si la session est encore valide.
interface User {
  id: number;
  email: string;
  is_admin: boolean;
}

interface AuthState {
  user: User | null;
  restore: () => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  register: (invitationToken: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

export const useAuth = create<AuthState>((set) => ({
  user: null,
  restore: async () => {
    try {
      set({ user: await apiFetch<User>("/users/me") });
    } catch {
      set({ user: null });
    }
  },
  login: async (email, password) => {
    set({ user: await apiFetch<User>("/auth/login", { method: "POST", body: { email, password } }) });
  },
  register: async (token, password) => {
    set({ user: await apiFetch<User>("/auth/register", { method: "POST", body: { token, password } }) });
  },
  logout: async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } finally {
      set({ user: null });
    }
  },
}));
