# ADR — Cognito authentication for the personal backend

Group-based authorization is implemented in this repository. Deployment and the live smoke test are pending. The operator confirmed there is no existing blog publishing client. Browser requirements below apply when an admin client exists. Its exact origin, callback and logout URLs remain environment inputs. See the [consumer inventory](auth-consumer-inventory.md) for open registrations.

The migration baseline is `2274bbd`. Its 336 tests passed before changes. A valid audience-bound Cognito access token permitted every mutation and private read. Its paths, request and response schemas, and FastAPI status codes are recorded in the [API reference](../README.md#api-endpoints). The OpenAPI comparison retained these contracts, with authentication descriptions updated for groups and the gateway.

## Identity and browser flow

Use one Cognito user pool per environment. Cognito owns email sign-in, password recovery, TOTP enrollment and token issuance. Restrict account creation to administrators, require TOTP in deployed pools, and enable deletion protection in production. Provision a public browser app client with authorization code as its only OAuth grant. Pass exact HTTPS callback and logout URLs per environment when the publishing client is ready. Until then, leave OAuth disabled on the app client. Each authorization request uses S256 PKCE, state and nonce. Use an OIDC client to validate the response, exchange the code, and remove callback parameters from browser history. Request `openid`, `email` and `profile`. Do not send a `resource` parameter: the pool defines no resource server, and access tokens are bound to the app client through `client_id`.

An admin frontend can use the existing static RackForest hosting. Hold tokens in memory, retain only the transient login transaction across the callback, and restart authorization after reload. Send the access token only to the configured backend origin. Revoke the refresh token on logout, clear local state and redirect to managed logout. Keep anonymous blog reads accessible independently of login.

## Backend contract

The backend follows Cognito’s own access-token model rather than the RFC 9068 profile. Cognito adds `aud` only for a resource binding, so the backend does not require or match it and relies on the exact `client_id` instead. Cognito administrators manage `posts-read` and `posts-write` membership in the AWS console, and Cognito writes the current membership into the access token’s `cognito:groups` claim at sign-in and refresh. No pre-token-generation trigger, resource server or custom scopes are used. [Cognito access tokens](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-access-token.html)

| Setting | Policy |
|---|---|
| COGNITO_ISSUER | Exact configured pool issuer. Require HTTPS in deployed environments. |
| COGNITO_CLIENT_ID | Exact ID of the dedicated public administration client. |
| COGNITO_JWKS_URL | Configured pool JWKS URL. Verify TLS and allow loopback HTTP only in isolated development and test stages. |
| API_GATEWAY_ID | Terraform sets the expected HTTP API ID on the FastAPI Lambda. |

API Gateway’s native JWT authorizer checks the signature, expiry and issuer on the five mutation routes. It uses `client_id` to match its configured audience when `aud` is absent. If the token carries the previous resource URI as `aud`, request a fresh access token without resource binding before writing. FastAPI enforces `posts-write` membership and rejects ID tokens. The default route still handles public and optionally authenticated reads. FastAPI verifies the signature and checks that the gateway's identity claims (`sub`, `jti`, `iss`, `client_id`, `token_use`) and route match the signed bearer and the request before running a Lambda mutation. The signature check keeps caller-supplied Lambda events from asserting arbitrary identity. [HTTP API JWT authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html)

FastAPI requires RS256, the configured issuer, the access token type, the exact client ID, and the existing subject, expiry, issued-at and JWT ID claims. JWKS uses the configured endpoint, an in-process cache, bounded timeouts and refresh throttling. `aud` is ignored when present. Optional-auth reads return 403 for invalid credentials. Valid tokens without a blog group can read the same content as anonymous users. [Cognito JWT verification](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-verifying-a-jwt.html)

| Requests | Anonymous | `posts-read` | `posts-write` |
|---|---|---|---|
| Public post listing, published reads, archive, RSS, published attachments | Allowed | Allowed | Allowed |
| Drafts and scheduled posts by UUID, including attachment list, metadata and download | 404 | Allowed | Allowed |
| Create, update, delete, explicit publish and attachment upload | Denied | Denied | Allowed |

FastAPI keeps its error envelope and correlation header. Gateway denials for mutations can return a gateway-generated 401 or 403 before Lambda runs, with a different body and without the application correlation ID. Obtain approval for this visible change before deploying it.

## RackForest PHP proxy

Forward the caller’s Authorization header to the API over HTTPS. Bypass shared cache reads and writes whenever the header is supplied, even if the bearer is invalid. Exclude credentials and signed URLs from cache keys and logs. Preserve the attachment download 302 and its `Cache-Control: no-store` response. Keep mutation requests and their responses out of the cache.

After successful publication, update or deletion, invalidate affected cached public list pages, UUID and date-permalink reads, attachment metadata, archive and RSS. Include old permalinks if any affected cached path changes. Verify that a warm cache never serves a draft or a signed download to an anonymous caller. The proxy’s existing publishing and purge workflow remains the operator’s responsibility. See the [staging procedure](cognito-smoke-test.md).

## Cutover and rollback

1. Confirm the publishing client and callback registrations. Review the real environment plan for in-place User Pool and HTTP API changes. Remove `jwt_secret_ssm_param_name` from external Terragrunt and local tfvars inputs. Keep previous artifacts, configuration and any shared signing secret available for rollback. Deploy the new `api-<hash>.zip`; the separate token-trigger Lambda and its pool configuration are removed, so stop sending the OAuth `resource` parameter. Leave raw Lambda event logging disabled because requests carry credentials.
2. In an approved environment, use the Cognito console to review existing identities and grant `posts-write` to authorized authors. Assign `posts-read` to read-only operators. Require password setup and TOTP for new users. Group membership is managed outside Terraform.
3. Run the [staging smoke test](cognito-smoke-test.md) before approving production. The emulator-backed tests exercise signed fixture tokens and the Python authorization policy. Hosted Login, group claims across refresh and gateway responses require live verification.
4. Release backend and admin client in a coordinated window. Writes can be denied while the new Lambda and protected routes roll out or while existing authors obtain new access tokens after their group assignment. Monitor sign-in success, unexpected 401s and 403s, JWKS failures, public synthetic reads and administrative operations. Record the baseline, observation period and owner before rollout.
5. Roll back both artifacts and their matching configurations on failed admin login, sustained excess auth failures, JWKS connectivity loss, a public-read regression or a failed admin smoke operation. Rehearse the restoration in staging. Keep legacy verification confined to the previous deployment artifact.
6. Retire shared issuance only after each consumer owner confirms migration and approves the decommission plan. Preserve shared infrastructure and business data until retention decisions are approved.

Access tokens expire after 15 minutes. A revoked session, disabled account or removed group can retain API access until its existing signed token expires. Refresh uses the current entitlements. Managed login has a separate browser session, so exercise its logout endpoint as well. [Token revocation](https://docs.aws.amazon.com/cognito/latest/developerguide/token-revocation.html), [authorization endpoint](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html)

## Cost

Authorization adds no Lambda: Cognito issues group claims natively. Read/write authorization uses the existing HTTP API and incurs no additional fixed monthly charge. DynamoDB remains on demand. Point-in-time recovery is enabled by default and adds backup charges. SFTP deployments use the existing Standard SSM parameter. [Lambda pricing](https://aws.amazon.com/lambda/pricing/), [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/)

Cognito Essentials includes 10,000 direct and social monthly active users in its free allowance. Lambda’s monthly free tier lists 1 million requests and 400,000 GB-seconds shared across applicable usage. API Gateway charges for received calls and outbound data after its introductory period, so budget usage rates for the approximately 2019 account. Cognito MAUs above the allowance and charges for logs, storage, requests and data transfer depend on actual consumption and region. [Cognito pricing](https://aws.amazon.com/cognito/pricing/), [Lambda pricing](https://aws.amazon.com/lambda/pricing/), [HTTP API pricing](https://aws.amazon.com/api-gateway/pricing/)
