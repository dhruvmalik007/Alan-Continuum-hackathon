import { defineAuth } from "@aws-amplify/backend";

/**
 * Cognito is the identity provider for both the Expo app and the FastAPI
 * auth service. The service verifies Cognito ID tokens; it never stores
 * passwords or refresh tokens.
 */
export const auth = defineAuth({
  loginWith: {
    email: true,
  },
});
