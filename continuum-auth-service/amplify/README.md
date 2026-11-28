# Amplify Auth (`continuum-auth-service`)

This folder is the AWS Amplify Gen 2 identity layer for the standalone
`continuum-auth-service`. It creates one Cognito user pool with email sign-in;
the FastAPI service verifies Cognito **ID tokens** and stores only the
`cognito_sub`, email and app state in PostgreSQL.

## Provision

Valid AWS credentials are required. They are not present in Qovery project,
environment or application variables, and the host `~/.aws` token is expired.

```bash
cd continuum-auth-service
npm install
aws sts get-caller-identity        # must return the hackathon IAM principal
npx ampx sandbox                   # local/dev Cognito stack + amplify_outputs.json
```

For a shared environment:

```bash
npx ampx pipeline-deploy --branch main
```

The generated `amplify_outputs.json` is gitignored. It contains the user-pool ID,
client ID and region needed by the FastAPI service:

| FastAPI variable | Amplify output |
| --- | --- |
| `AUTH_MODE` | `cognito` |
| `COGNITO_REGION` | `auth.aws_region` |
| `COGNITO_USER_POOL_ID` | `auth.user_pool_id` |
| `COGNITO_CLIENT_ID` | `auth.user_pool_client_id` |

The Expo app reads `EXPO_PUBLIC_AMPLIFY_OUTPUTS` (the JSON object as a string) or
a copied `frontend/amplify_outputs.json`. Keep `EXPO_PUBLIC_AUTH_MODE=dev` to
preserve the offline demo.

## Boundary

- **Amplify Auth** owns credentials, Cognito sessions, MFA and token refresh.
- **continuum-auth-service** owns the single application state, PostgreSQL rows,
  Alembic migrations and the API used by the app.
- The service never receives a password or refresh token; it only verifies the
  short-lived ID token on each request.
