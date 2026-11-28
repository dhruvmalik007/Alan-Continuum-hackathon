import { create } from "zustand";

import {
  AuthApiError,
  type AuthSessionView,
  type AuthStateView,
  type AuthUserView,
  createAuthApi,
} from "@/services/authApi";
import {
  type AuthProvider,
  type AuthSession,
  createAuthProvider,
} from "@/services/authProvider";

export type AuthStatus =
  | "idle"
  | "loading"
  | "anonymous"
  | "authenticated"
  | "error";

export interface AuthApiLike {
  syncSession(
    token: string,
    input?: { member_ref?: string; display_name?: string },
  ): Promise<AuthSessionView>;
  getSession(token: string): Promise<AuthSessionView>;
  logout(token: string): Promise<void>;
  getState(token: string): Promise<AuthStateView>;
  putState(
    token: string,
    data: Record<string, unknown>,
    version: number,
  ): Promise<AuthStateView>;
}

export interface AuthStore {
  status: AuthStatus;
  user: AuthUserView | null;
  session: AuthSessionView["session"] | null;
  state: AuthStateView | null;
  token: string | null;
  error: string | null;
  bootstrap: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<void>;
  syncMember: (memberRef: string, displayName?: string) => Promise<void>;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
  saveState: (data: Record<string, unknown>) => Promise<void>;
}

interface AuthDeps {
  provider: AuthProvider | null;
  api: AuthApiLike | null;
}

function messageFor(error: unknown): string {
  if (error instanceof AuthApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Erreur d'authentification.";
}

export function createAuthStore({ provider, api }: AuthDeps) {
  return create<AuthStore>()((set, get) => {
    const applySession = (session: AuthSession, view: AuthSessionView) => {
      set({
        status: "authenticated",
        token: session.idToken,
        user: view.user,
        session: view.session,
        state: view.state,
        error: null,
      });
    };

    const clear = () => {
      set({
        status: "anonymous",
        user: null,
        session: null,
        state: null,
        token: null,
        error: null,
      });
    };

    const requireDeps = () => {
      if (!provider || !api) {
        throw new Error("Le service d'authentification n'est pas configuré.");
      }
      return { provider, api };
    };

    return {
      status: "idle",
      user: null,
      session: null,
      state: null,
      token: null,
      error: null,

      async bootstrap() {
        console.info("[continuum-auth] bootstrap", {
          hasProvider: Boolean(provider),
          hasApi: Boolean(api),
        });
        if (!provider || !api) {
          clear();
          return;
        }
        set({ status: "loading", error: null });
        try {
          const session = await provider.getSession();
          console.info("[continuum-auth] provider session", {
            hasSession: Boolean(session),
          });
          if (!session) {
            clear();
            return;
          }
          const view = await api.syncSession(session.idToken);
          console.info("[continuum-auth] synced", {
            memberRef: view.user.member_ref,
          });
          applySession(session, view);
        } catch (error) {
          console.info("[continuum-auth] bootstrap failed", {
            type: error instanceof Error ? error.name : typeof error,
          });
          if (error instanceof AuthApiError && error.status === 401) {
            clear();
            return;
          }
          set({ status: "error", error: messageFor(error) });
        }
      },

      async signIn(email, password) {
        try {
          const deps = requireDeps();
          set({ status: "loading", error: null });
          await deps.provider.signIn(email, password);
          const session = await deps.provider.getSession();
          if (!session) throw new Error("Session Amplify introuvable.");
          const view = await deps.api.syncSession(session.idToken);
          applySession(session, view);
        } catch (error) {
          set({ status: "error", error: messageFor(error) });
        }
      },

      async syncMember(memberRef, displayName) {
        const { token } = get();
        if (!token) {
          set({ status: "error", error: "Connectez-vous d'abord." });
          return;
        }
        try {
          const view = await requireDeps().api.syncSession(token, {
            member_ref: memberRef,
            display_name: displayName,
          });
          set({
            user: view.user,
            session: view.session,
            state: view.state,
            status: "authenticated",
            error: null,
          });
        } catch (error) {
          set({ status: "error", error: messageFor(error) });
        }
      },

      async signOut() {
        const token = get().token;
        try {
          if (token && api) await api.logout(token);
        } catch {
          // The local state is cleared even if the auth service is unreachable.
        }
        try {
          if (provider) await provider.signOut();
        } catch {
          // Amplify may already have discarded the session.
        }
        clear();
      },

      async refresh() {
        const token = get().token;
        if (!token || !api) return;
        try {
          const view = await api.getSession(token);
          set({
            user: view.user,
            session: view.session,
            state: view.state,
            status: "authenticated",
            error: null,
          });
        } catch (error) {
          set({ status: "error", error: messageFor(error) });
        }
      },

      async saveState(data) {
        const { token, state } = get();
        if (!token || !api || !state) {
          set({ status: "error", error: "Session non synchronisée." });
          return;
        }
        try {
          const updated = await api.putState(token, data, state.version);
          set({ state: updated, status: "authenticated", error: null });
        } catch (error) {
          if (error instanceof AuthApiError && error.currentVersion) {
            set({
              status: "error",
              error: "Cet état a été modifié sur un autre appareil.",
            });
            return;
          }
          set({ status: "error", error: messageFor(error) });
        }
      },
    };
  });
}

const api = createAuthApi();
const provider = createAuthProvider();

export const useAuthStore = createAuthStore({
  provider,
  api,
});

if (typeof globalThis !== "undefined") {
  (globalThis as { __continuumAuth?: unknown }).__continuumAuth = {
    provider,
    api,
    useAuthStore,
  };
}
