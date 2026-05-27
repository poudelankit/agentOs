import { create } from "zustand";
import { persist } from "zustand/middleware";
import { auth, type User } from "@/lib/api";

// ── Helpers: keep localStorage + cookie in sync ───────────────────────────────
// The session cookie is read by Next.js edge middleware for route protection.
// The access_token in localStorage is read by the axios interceptor for API calls.

function _persistToken(token: string) {
  if (typeof window === "undefined") return;
  localStorage.setItem("access_token", token);
  // SameSite=Lax, no HttpOnly (must be readable by JS for SSR rewrites)
  const maxAge = 24 * 60 * 60; // 24h — matches JWT access token expiry
  document.cookie = `agentos_session=1; path=/; max-age=${maxAge}; SameSite=Lax`;
}

function _clearToken() {
  if (typeof window === "undefined") return;
  localStorage.removeItem("access_token");
  document.cookie = "agentos_session=; path=/; max-age=0; SameSite=Lax";
}

interface AuthState {
  user: User | null;
  accessToken: string | null;
  isAuthenticated: boolean;
  /** Full login flow — calls API, stores token, fetches /me */
  login: (email: string, password: string) => Promise<void>;
  /** Accept an already-obtained token (used after register) */
  loginWithToken: (token: string) => Promise<void>;
  logout: () => void;
  fetchMe: () => Promise<void>;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      isAuthenticated: false,

      login: async (email, password) => {
        const data = await auth.login({ email, password });
        _persistToken(data.access_token);
        set({ accessToken: data.access_token, isAuthenticated: true });
        await get().fetchMe();
      },

      loginWithToken: async (token: string) => {
        _persistToken(token);
        set({ accessToken: token, isAuthenticated: true });
        await get().fetchMe();
      },

      logout: () => {
        _clearToken();
        set({ user: null, accessToken: null, isAuthenticated: false });
      },

      fetchMe: async () => {
        try {
          const user = await auth.me();
          set({ user, isAuthenticated: true });
        } catch {
          _clearToken();
          set({ user: null, accessToken: null, isAuthenticated: false });
        }
      },
    }),
    {
      name: "agentos-auth",
      partialize: (state) => ({
        accessToken: state.accessToken,
        isAuthenticated: state.isAuthenticated,
      }),
    }
  )
);
