import { describe, expect, it, vi } from "vitest";

import { AuthApi } from "./authApi";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const sessionView = {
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

describe("AuthApi", () => {
  it("syncs the session with the Cognito ID token and snake_case member ref", async () => {
    const fetcher = vi.fn(async () => json(sessionView));
    const api = new AuthApi("https://auth.test", fetcher as unknown as typeof fetch);

    const result = await api.syncSession("id-token", {
      member_ref: "mem_7e039585",
      display_name: "Jeanne",
    });

    expect(result.user.email).toBe("jeanne@example.test");
    expect(fetcher).toHaveBeenCalledWith(
      "https://auth.test/v1/session",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          member_ref: "mem_7e039585",
          display_name: "Jeanne",
        }),
        headers: expect.objectContaining({
          Authorization: "Bearer id-token",
        }),
      }),
    );
  });

  it("binds the fetcher so native fetch keeps its global receiver", async () => {
    let receiver: unknown;
    const fetcher = vi.fn(function (this: unknown) {
      receiver = this;
      return Promise.resolve(json(sessionView));
    });
    const api = new AuthApi("https://auth.test", fetcher as unknown as typeof fetch);

    await api.getSession("id-token");

    expect(receiver).toBe(globalThis);
  });

  it("surfaces optimistic-concurrency conflicts", async () => {
    const fetcher = vi.fn(async () =>
      json(
        {
          detail: "State version conflict",
          reason: "version_conflict",
          current_version: 2,
        },
        409,
      ),
    );
    const api = new AuthApi("https://auth.test", fetcher as unknown as typeof fetch);

    await expect(api.putState("id-token", { step: "documents" }, 1)).rejects.toMatchObject({
      status: 409,
      reason: "version_conflict",
      currentVersion: 2,
    });
  });

  it("accepts the empty logout response", async () => {
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }));
    const api = new AuthApi("https://auth.test", fetcher as unknown as typeof fetch);

    await expect(api.logout("id-token")).resolves.toBeUndefined();
  });

  it("maps network failures to a safe error", async () => {
    const fetcher = vi.fn(async () => {
      throw new Error("socket closed with token abc");
    });
    const api = new AuthApi("https://auth.test", fetcher as unknown as typeof fetch);

    await expect(api.getSession("id-token")).rejects.toMatchObject({
      status: 0,
      message: "Service d'authentification injoignable.",
    });
  });
});
