export interface AuthSession {
  userId: string;
  idToken: string;
  accessToken?: string;
  email?: string;
}

export interface AuthProvider {
  signIn(email: string, password: string): Promise<void>;
  signOut(): Promise<void>;
  getSession(): Promise<AuthSession | null>;
}

let configured = false;

async function configureAmplify(): Promise<void> {
  if (configured) return;
  const outputs = process.env.EXPO_PUBLIC_AMPLIFY_OUTPUTS;
  if (!outputs) {
    throw new Error("Amplify n'est pas configuré sur cet appareil.");
  }
  await import("react-native-get-random-values");
  const { Amplify } = await import("aws-amplify");
  Amplify.configure(
    JSON.parse(outputs) as Parameters<typeof Amplify.configure>[0],
  );
  configured = true;
}

/**
 * Amplify owns credentials and token refresh. The FastAPI auth service only
 * receives the short-lived Cognito ID token.
 */
export class AmplifyAuthProvider implements AuthProvider {
  async signIn(email: string, password: string): Promise<void> {
    await configureAmplify();
    const { signIn } = await import("aws-amplify/auth");
    const result = await signIn({ username: email, password });
    if (result.nextStep.signInStep !== "DONE") {
      throw new Error(`Connexion incomplète : ${result.nextStep.signInStep}`);
    }
  }

  async signOut(): Promise<void> {
    await configureAmplify();
    const { signOut } = await import("aws-amplify/auth");
    await signOut();
  }

  async getSession(): Promise<AuthSession | null> {
    await configureAmplify();
    const { fetchAuthSession } = await import("aws-amplify/auth");
    const session = await fetchAuthSession();
    const idToken = session.tokens?.idToken;
    if (!idToken) return null;
    const payload = idToken.payload as Record<string, unknown>;
    return {
      userId: typeof payload.sub === "string" ? payload.sub : "",
      idToken: idToken.toString(),
      accessToken: session.tokens?.accessToken?.toString(),
      email: typeof payload.email === "string" ? payload.email : undefined,
    };
  }
}

/**
 * Local/demo provider. It trusts a static token configured at build time and
 * is only selected with EXPO_PUBLIC_AUTH_MODE=dev. Never use in production.
 */
export class DevAuthProvider implements AuthProvider {
  constructor(private readonly token: string) {}

  async signIn(): Promise<void> {
    if (!this.token) throw new Error("Jeton de démonstration absent.");
  }

  async signOut(): Promise<void> {
    // The dev token is static; there is no provider session to clear.
  }

  async getSession(): Promise<AuthSession | null> {
    if (!this.token) return null;
    return { userId: "dev", idToken: this.token, email: "dev@localhost" };
  }
}

export function createAuthProvider(): AuthProvider | null {
  if (process.env.EXPO_PUBLIC_AUTH_MODE === "dev") {
    const token = process.env.EXPO_PUBLIC_AUTH_DEV_TOKEN?.trim();
    return token ? new DevAuthProvider(token) : null;
  }
  if (process.env.EXPO_PUBLIC_AUTH_MODE !== "amplify") return null;
  return new AmplifyAuthProvider();
}
