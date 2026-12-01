# ADR — Cognito authentication for the personal backend

Proposed for review. The operator confirmed there is no existing blog publishing client. Browser requirements below apply when an admin client exists. Its exact origin, callback and logout URLs remain environment inputs. See the [consumer inventory](auth-consumer-inventory.md) for open registrations.

## Identity and browser flow

Use one Cognito user pool per environment. Cognito owns email sign-in, password recovery, TOTP enrollment and token issuance. Restrict account creation to administrators, require TOTP in deployed pools, and enable deletion protection in production. Provision a public browser app client with authorization code as its only OAuth grant. Register exact HTTPS callback and logout URLs per environment. Each authorization request uses S256 PKCE, state and nonce. Use an OIDC client to validate the response, exchange the code, and remove callback parameters from browser history. Request openid, email and profile.

The admin frontend remains a static RackForest deployment. Hold tokens in memory, retain only the transient login transaction across the callback, and restart authorization after reload. Send the access token only to the configured backend origin. Revoke the refresh token on logout, clear local state and redirect to managed logout. Keep anonymous blog reads accessible independently of login.

## Backend contract

API Gateway forwards requests to FastAPI on the existing default route. Configure Lambda from trusted infrastructure outputs for its environment:

| Setting | Policy |
|---|---|
| COGNITO_ISSUER | Exact pool issuer. Require HTTPS in deployed environments. |
| COGNITO_CLIENT_ID | Exact ID of the dedicated public administration client. |
| COGNITO_JWKS_URL | Pool JWKS URL configured independently of request data. Verify TLS. Allow local HTTP only for isolated development and tests. |
| COGNITO_ADMIN_GROUP | Exact membership in blog-admin for privileged operations. |
| Resource binding and custom scope | Initial policy uses a dedicated client and group. Leave resource binding and custom scopes disabled for this client. If a bound audience is introduced, configure its exact URI and require it on all tokens for this API. |

Verify RS256 signatures with a process-cached JWKS fetched from the configured endpoint. Select keys by kid, bound timeouts and refresh frequency, and refresh on rotation. Fail closed when a key is unavailable. Keep decoded claims local to the request. Require sub, exp, iat, exact iss and client_id, and token_use equal to access. Reject ID tokens, unexpected bound audiences and HS256 tokens. An absent jti is valid. AWS documents separate access and ID signing keys and resource-dependent access-token audience. [JWT verification](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-verifying-a-jwt.html), [access tokens](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-access-token.html)

Public routes keep their publication filters. Optional-auth routes validate every supplied credential, including malformed headers. A valid ordinary user gets the public view. Only authenticated members of blog-admin may access drafts, scheduled posts, private attachments or signed downloads, or mutate or publish content. Preserve existing hidden-object and 403 responses and correlation IDs. Machine clients receive separate identities and scopes for their own APIs.

## Cutover and rollback

1. Confirm the publishing client and callback registrations, review the environment plan, and retain prior frontend and backend deployment artifacts, configuration and signing-secret IAM access. Provision Cognito only in an explicitly approved environment.
2. Create new administrator accounts, require password setup and MFA, and assign blog-admin explicitly. Preserve business user IDs where needed through verified mappings. Legacy refresh tokens expire under the old system.
3. Smoke-test code exchange, MFA, renewal and logout with real Cognito. With anonymous, ordinary and admin identities, exercise public reads, draft visibility, private download redirects, writes and publishing.
4. Release backend and admin client in a coordinated window. Monitor sign-in success, unexpected 403s, JWKS failures, public synthetic reads and administrative operations. Record the baseline, observation period and owner before rollout.
5. Roll back both artifacts and their matching configurations on failed admin login, sustained excess auth failures, JWKS connectivity loss, a public-read regression or a failed admin smoke operation. Rehearse the restoration in staging. Keep legacy verification confined to the previous deployment artifact.
6. Retire shared issuance only after each consumer owner confirms migration and approves the decommission plan. Preserve shared infrastructure and business data until retention decisions are approved.

Use short-lived access tokens (proposed 15 minutes). A revoked session, disabled account or removed group can retain API access until the signed token expires under offline verification. Managed login has a separate browser session, so exercise its logout endpoint as well. [Token revocation](https://docs.aws.amazon.com/cognito/latest/developerguide/token-revocation.html), [authorization endpoint](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html)
