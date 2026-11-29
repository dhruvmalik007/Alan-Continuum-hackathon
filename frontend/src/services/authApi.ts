export interface AuthUserView {
  id: string;
  email: string;
  display_name: string;
  member_ref: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuthSessionRecordView {
  id: string;
  created_at: string;
  last_seen_at: string;
  revoked_at: string | null;
}

export interface AuthStateView {
  data: Record<string, unknown>;
  version: number;
  updated_at: string;
}

export interface AuthSessionView {
  user: AuthUserView;
  session: AuthSessionRecordView;
  state: AuthStateView;
}

export interface AuthMeView {
  user: AuthUserView;
  state_version: number;
}

export interface SessionSyncInput {
  member_ref?: string;
  display_name?: string;
}

export class AuthApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly reason?: string,
    readonly currentVersion?: number,
  ) {
    super(message);
    this.name = "AuthApiError";
  }
}

type Fetcher = typeof fetch;

export class AuthApi {
  private readonly baseUrl: string;
  private readonly fetcher: Fetcher;

  constructor(baseUrl: string, fetcher: Fetcher = fetch) {
    this.baseUrl = baseUrl;
    // Native fetch throws "Illegal invocation" when called as this.fetcher(...)
    // in a browser; bind it so its receiver stays the global object.
    this.fetcher = fetcher.bind(globalThis) as Fetcher;
  }

  private async request<T>(
    path: string,
    token: string,
    init: RequestInit = {},
  ): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20_000);
    try {
      const response = await this.fetcher(`${this.baseUrl}${path}`, {
        ...init,
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
          ...(init.headers ?? {}),
        },
        signal: controller.signal,
      });
      if (response.status === 204) return undefined as T;
      const text = await response.text();
      const payload = text ? JSON.parse(text) : {};
      if (!response.ok) {
        throw new AuthApiError(
          response.status,
          payload.detail ?? "Auth request failed",
          payload.reason,
          payload.current_version,
        );
      }
      return payload as T;
    } catch (error) {
      if (error instanceof AuthApiError) throw error;
      if (error instanceof Error && error.name === "AbortError") {
        throw new AuthApiError(0, "Le service d'authentification ne répond pas.");
      }
      throw new AuthApiError(0, "Service d'authentification injoignable.");
    } finally {
      clearTimeout(timer);
    }
  }

  syncSession(token: string, input: SessionSyncInput = {}): Promise<AuthSessionView> {
    return this.request<AuthSessionView>("/v1/session", token, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  getSession(token: string): Promise<AuthSessionView> {
    return this.request<AuthSessionView>("/v1/session", token);
  }

  me(token: string): Promise<AuthMeView> {
    return this.request<AuthMeView>("/v1/me", token);
  }

  logout(token: string): Promise<void> {
    return this.request<void>("/v1/session", token, { method: "DELETE" });
  }

  getState(token: string): Promise<AuthStateView> {
    return this.request<AuthStateView>("/v1/state", token);
  }

  putState(
    token: string,
    data: Record<string, unknown>,
    version: number,
  ): Promise<AuthStateView> {
    return this.request<AuthStateView>("/v1/state", token, {
      method: "PUT",
      body: JSON.stringify({ data, version }),
    });
  }
}

export function createAuthApi(): AuthApi | null {
  const baseUrl = process.env.EXPO_PUBLIC_AUTH_API_URL?.trim();
  if (!baseUrl) return null;
  return new AuthApi(baseUrl.replace(/\/+$/, ""));
}
