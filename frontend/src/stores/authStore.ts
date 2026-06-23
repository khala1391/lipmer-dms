import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface AuthUser {
  id: string;
  username: string;
  email: string;
  roles: string[];
  permissions: string[];
}

interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  user: AuthUser | null;
  setTokens: (access: string, refresh: string, user: AuthUser) => void;
  logout: () => void;
  hasPerm: (code: string) => boolean;
  hasRole: (name: string) => boolean;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      setTokens: (access, refresh, user) =>
        set({ accessToken: access, refreshToken: refresh, user }),
      logout: () => set({ accessToken: null, refreshToken: null, user: null }),
      hasPerm: (code) => {
        const perms = get().user?.permissions ?? [];
        return perms.includes("*") || perms.includes(code);
      },
      hasRole: (name) => get().user?.roles.includes(name) ?? false,
    }),
    { name: "dms-auth" }
  )
);
