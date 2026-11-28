import { afterEach, describe, expect, it } from "vitest";

import { createAuthProvider, DevAuthProvider } from "./authProvider";

const originalMode = process.env.EXPO_PUBLIC_AUTH_MODE;
const originalToken = process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN;

afterEach(() => {
  if (originalMode === undefined) delete process.env.EXPO_PUBLIC_AUTH_MODE;
  else process.env.EXPO_PUBLIC_AUTH_MODE = originalMode;
  if (originalToken === undefined) delete process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN;
  else process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN = originalToken;
});

describe("createAuthProvider", () => {
  it("uses the static dev token when AUTH_MODE=dev", async () => {
    process.env.EXPO_PUBLIC_AUTH_MODE = "dev";
    process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN = "dev-token";

    const provider = createAuthProvider();

    expect(provider).toBeInstanceOf(DevAuthProvider);
    await expect(provider!.getSession()).resolves.toMatchObject({
      idToken: "dev-token",
      email: "dev@localhost",
    });
  });

  it("stays anonymous in dev mode without a token", () => {
    process.env.EXPO_PUBLIC_AUTH_MODE = "dev";
    delete process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN;

    expect(createAuthProvider()).toBeNull();
  });

  it("stays anonymous when no auth mode is configured", () => {
    delete process.env.EXPO_PUBLIC_AUTH_MODE;

    expect(createAuthProvider()).toBeNull();
  });
});
