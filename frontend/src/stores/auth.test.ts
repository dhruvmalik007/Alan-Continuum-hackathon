import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  AuthSessionView,
  AuthStateView,
} from "@/services/authApi";
import type { AuthProvider, AuthSession } from "@/services/authProvider";
import { createAuthStore, type AuthApiLike } from "./auth";

vi.mock("@/services/session", () => ({
  getDevToken: vi.fn(async () => null),
  setDevToken: vi.fn(async () => undefined),
  getAuthDevToken: vi.fn(async () => null),
  setAuthDevToken: vi.fn(async () => undefined),
  clearAuthDevToken: vi.fn(async () => undefined),
  clearDevToken: vi.fn(async () => undefined),
}));

const originalMode = process.env.EXPO_PUBLIC_AUTH_MODE;
const originalDevToken = process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN;

afterEach(() => {
  if (originalMode === undefined) delete process.env.EXPO_PUBLIC_AUTH_MODE;
  else process.env.EXPO_PUBLIC_AUTH_MODE = originalMode;
  if (originalDevToken === undefined) delete process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN;
  else process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN = originalDevToken;
});

const sessionView: AuthSessionView = {
  user: {
    id: "usr_1",
    email: "jeanne@example.test",
    display_name: "Jeanne",
    member_ref: "mem_7e039585",
    created_at: "2026-11-28T10:00:00Z",
    updated_at: "2026-11-28T10:00:00Z",
  },
  session: {
    id: "ses_1",
    created_at: "2026-11-28T10:00:00Z",
    last_seen_at: "2026-11-28T10:00:00Z",
    revoked_at: null,
  },
  state: {
    data: {},
    version: 1,
    updated_at: "2026-11-28T10:00:00Z",
  },
};

class FakeProvider implements AuthProvider {
  signedIn = false;
  signedOut = false;
  session: AuthSession | null = {
    userId: "sub-jeanne",
    idToken: "id-token",
    email: "jeanne@example.test",
  };

  async signIn(): Promise<void> {
    this.signedIn = true;
  }

  async signOut(): Promise<void> {
    this.signedOut = true;
    this.session = null;
  }

  async getSession(): Promise<AuthSession | null> {
    return this.session;
  }
}

class FakeApi implements AuthApiLike {
  syncedToken: string | null = null;
  syncedInput: Record<string, unknown> | null = null;
  loggedOutToken: string | null = null;

  async syncSession(
    token: string,
    input: { member_ref?: string; display_name?: string } = {},
  ): Promise<AuthSessionView> {
    this.syncedToken = token;
    this.syncedInput = input;
    return sessionView;
  }

  async getSession(): Promise<AuthSessionView> {
    return sessionView;
  }

  async logout(token: string): Promise<void> {
    this.loggedOutToken = token;
  }

  async getState(): Promise<AuthStateView> {
    return sessionView.state;
  }

  async putState(
    _token: string,
    data: Record<string, unknown>,
    version: number,
  ): Promise<AuthStateView> {
    return { ...sessionView.state, data, version: version + 1 };
  }
}

describe("auth store", () => {
  it("becomes anonymous when Amplify or the auth API is not configured", async () => {
    const store = createAuthStore({ provider: null, api: null });

    await store.getState().bootstrap();

    expect(store.getState().status).toBe("anonymous");
  });

  it("creates the session through sync when a provider session exists", async () => {
    const provider = new FakeProvider();
    const api = new FakeApi();
    const store = createAuthStore({ provider, api });

    await store.getState().bootstrap();

    expect(api.syncedToken).toBe("id-token");
    expect(store.getState().status).toBe("authenticated");
    expect(store.getState().user?.member_ref).toBe("mem_7e039585");
  });

  it("signs in through Amplify and syncs one application state", async () => {
    const provider = new FakeProvider();
    const api = new FakeApi();
    const store = createAuthStore({ provider, api });

    await store.getState().signIn("jeanne@example.test", "secret");

    expect(provider.signedIn).toBe(true);
    expect(api.syncedToken).toBe("id-token");
    expect(store.getState().status).toBe("authenticated");
    expect(store.getState().token).toBe("id-token");
    expect(store.getState().user?.member_ref).toBe("mem_7e039585");
    expect(store.getState().state?.version).toBe(1);
  });

  it("links the existing mem_ reference after onboarding", async () => {
    const provider = new FakeProvider();
    const api = new FakeApi();
    const store = createAuthStore({ provider, api });
    await store.getState().signIn("jeanne@example.test", "secret");

    await store.getState().syncMember("mem_7e039585", "Jeanne");

    expect(api.syncedInput).toEqual({
      member_ref: "mem_7e039585",
      display_name: "Jeanne",
    });
  });

  it("scopes the dev token per member so a second patient does not conflict", async () => {
    process.env.EXPO_PUBLIC_AUTH_MODE = "dev";
    process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN = "base-token";
    const provider = new FakeProvider();
    const api = new FakeApi();
    const store = createAuthStore({ provider, api });
    await store.getState().signIn("jeanne@example.test", "secret");

    await store.getState().syncMember("mem_12345678", "Louis");

    expect(api.syncedToken).toBe("base-token:mem_12345678");
    expect(store.getState().token).toBe("base-token:mem_12345678");
    expect(store.getState().status).toBe("authenticated");
  });

  it("saves state with optimistic versioning", async () => {
    const provider = new FakeProvider();
    const api = new FakeApi();
    const store = createAuthStore({ provider, api });
    await store.getState().signIn("jeanne@example.test", "secret");

    await store.getState().saveState({ step: "profile" });

    expect(store.getState().state?.version).toBe(2);
    expect(store.getState().state?.data).toEqual({ step: "profile" });
  });

  it("clears local state on sign out", async () => {
    const provider = new FakeProvider();
    const api = new FakeApi();
    const store = createAuthStore({ provider, api });
    await store.getState().signIn("jeanne@example.test", "secret");

    await store.getState().signOut();

    expect(provider.signedOut).toBe(true);
    expect(api.loggedOutToken).toBe("id-token");
    expect(store.getState().status).toBe("anonymous");
    expect(store.getState().user).toBeNull();
    expect(store.getState().token).toBeNull();
  });

  it("reports auth failures without leaking the password", async () => {
    const provider = new FakeProvider();
    provider.signIn = vi.fn(async () => {
      throw new Error("Identifiants incorrects.");
    });
    const api = new FakeApi();
    const store = createAuthStore({ provider, api });

    await store.getState().signIn("jeanne@example.test", "secret");

    expect(store.getState().status).toBe("error");
    expect(store.getState().error).toBe("Identifiants incorrects.");
    expect(store.getState().error).not.toContain("secret");
  });
});
