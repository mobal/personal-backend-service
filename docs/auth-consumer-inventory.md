# Task 00 — legacy authentication consumers

Status: source inventory, pending operational reconciliation. The authoring client used against the live blog is unconfirmed. The verified blog write client is the backend's Bruno collection. Its CI configuration targets Docker. A test client alone does not establish how an administrator publishes today.

## Consumers and dependencies

| Component and source | Observed contract | Migration dependency |
|---|---|---|
| personal-backend-service, `app/jwt_bearer.py`, `app/settings.py`, `app/dependencies.py` | Validates HS256 locally with a decrypted, cached SSM signing secret. Requires exp, iat, aud, sub and jti. Audience is exactly `https://{stage}-{app_name}`. Does not check issuer, group, scope, token use or revocation status. | Replace the verifier and privilege decision together before enabling other users. Preserve the SSH publishing password separately. |
| dashboard, `src/services/authService.js` | Browser submits password and refresh grants to POST /oauth/token and an access token to POST /oauth/revoke. Stores both tokens in localStorage. Uses sub as the user-service profile key. No blog write integration identified. | Migrate the browser separately, preserve the profile lookup and verify the resource audience. The login request omits resource. |
| auth-service → user-service, `app/services/auth_service.py`, `app/clients/user_service_client.py` | Auth-service issues and caches its own client-credentials token for `{stage}-user-service` internally. Looks up users by email or ID and validates passwords by user ID. HTTP token endpoint traffic alone misses this machine consumer. | Determine which profile calls survive migration and assign a dedicated machine identity only where required. |
| user-service, `app/security/authorization.py` on main and user/role services on develop | Owns profile records and legacy IDs. Main uses nested user roles, including root for administrative writes. Develop documents users:read/write, roles:read/write and hierarchical roles. | Confirm deployed revision, self-access rules and ID mapping. Keep profile and role lifecycle independently operational. |
| matcher-service, `app/security.py`, `app/settings.py`, README | Catalogue API verifies an external HS256 issuer and audience (development defaults dev-auth-service and https://dev-matcher-service). Its manual CLI example supplies an existing token. | Identify deployed callers and issuer configuration, preserve its own 401 contract and resource audience. |
| backend Bruno and GitHub Actions, `bruno/collections/personal-backend-service/opencollection.yml`, `.github/workflows/ci.yml` | Runner signs local HS256 JWTs directly. Exercises admin writes without contacting the issuer. | Replace signing fixtures and test issuance, renewal, denial and CRUD. |
| auth-service Bruno, Postman and integration tests | Exercise grant, login, PKCE, refresh and revoke endpoints. Seeded clients demonstrate API support. | Inventory separately from deployed registrations. Migrate or retire suites alongside their service. |
| personal-blog-fe, `src/lib/api.ts` | Browser uses generated GET operations for post list, UUID, date path and attachment list. | Preserve anonymous reads. Generated write definitions do not identify a live caller. |
| static-blog-proxy, README and Apache configuration | Forwards authenticated traffic, bypasses cache for it, serves public reads on shared hosting. Its purge bearer credential is separate. | Verify forwarded Authorization headers, cache isolation, redirects and anonymous reads on RackForest. |

## Issuance and authorization

Auth-service exposes GET /oauth/authorize, GET and POST /login, POST /oauth/token and POST /oauth/revoke. Token grants include authorization code (browser S256 PKCE), password, refresh token and client credentials. Refresh consumes the legacy refresh token. The issuer defaults the audience to its own stage-qualified identity when no audience is supplied. The resource registry controls explicit resource indicators and allowed machine clients. Scope mappings come from the stage role-scopes table. Local seeds include root → tokens:revoke, users:read, users:write and posts:write → posts:write. These examples are insufficient to infer deployed entitlements. See auth-service's README, OAuth router and AuthService.

The blog does not compare post author metadata to sub. Any accepted bearer currently enables privileged handlers or private reads. Revoking a token at the issuer does not invalidate a signature already accepted offline by the blog.

## Backend endpoint inventory

Post paths below are relative to `/api/v1/posts`. The API Gateway HTTP API forwards its default route to Lambda. FastAPI applies route-level authentication.

| Access today | Operation | Required migration behavior |
|---|---|---|
| Public | GET /health and /rss.xml, GET post collection, /archive and /{year}/{month}/{day}/{slug} | Keep public. Lists, archive, article lookup and feed retain publication filters. |
| Optional bearer | GET /{uuid} | Published posts visible anonymously. Restrict additional visibility of drafts and scheduled posts to admins. Preserve hiding of deleted posts. |
| Optional bearer | GET /{post_uuid}/attachments, /{post_uuid}/attachments/{attachment_uuid}, and its /download | Apply parent visibility before returning metadata or issuing an S3 redirect. |
| Required bearer | POST collection, PUT and DELETE /{uuid}, POST /{uuid}/publish, POST /{post_uuid}/attachments | Require human blog administrator privileges for every operation. |

The optional dependency branches on absence of the Authorization header. Supplied invalid credentials go through the required verifier and return 403. Preserve the existing status/id/message error body and correlation header. Anonymous private-object lookups retain their existing hidden-object response.

## Infrastructure evidence

The backend module reads the signing parameter through SSM IAM permissions and passes its name to Lambda. Platform main (b82d9b4) wires the dev Terragrunt parameters dependency through personal/modules/personal-backend-service. The module source points at the backend repository root on develop. Platform develop (080844a) instead references the infrastructure subdirectory on develop, with separate auth-service, user-service and backend stacks under personal/dev/eu-central-1. Confirm the applied module path, revision, stage and state before planning changes. A change to backend main alone does not update either reference. Shared signing material still has multiple consumers.

### Deployed dev registry

A read-only DynamoDB scan in eu-central-1 projected only registration metadata. The services table returned one client, auth-service, with users:read and no explicit grant list. The audiences table returned https://dev-personal-backend-service with user-service as its sole allowed client. The role-scopes table was empty. These tables disagree on the registered machine client for the blog. Confirm the intended owner and grant before provisioning a replacement. A registration also cannot identify the operator of a manually issued bearer. Other regions, accounts and stages remain unverified.

## Test evidence

The backend baseline at fc43252 passed all 91 cases in tests/unit/test_auth.py, tests/integration/test_posts_api.py and tests/integration/test_attachments_api.py. These exercise bearer parsing, bad and expired tokens, required claims, protected writes, draft visibility, rejected credentials on optional routes and attachment access. tests/integration/test_health_api.py covers correlation headers. Backend Bruno includes missing/expired bearer requests, CRUD and signed downloads. The baseline uses HS256 and cannot establish RSA rotation, issuer/client binding, JWKS outage behavior, or distinctions between admin and ordinary authenticated readers. Auth-service's integration and Bruno suites cover grants and revocation separately.

## Search coverage and open evidence

Searched local tracked sources under ~/src for OAuth token, authorize and revoke paths, legacy login paths, auth-service names, signing-parameter references and blog API routes. Cross-checked accessible mobal GitHub default-branch code and repository names. Local snapshots include dashboard 34ee95d, personal-blog-fe 38e2e61, matcher-service 518b090, static-blog-proxy d4cdb48, auth-service 3a1d1ed and user-service main 39337d3 / develop 24dd413. Search results and branch tips describe source, not deployed usage.

Before closing discovery:

1. Record the publishing operator's actual tool, repository or manual flow and the target environment. Confirm callback/logout origins if there is a browser admin.
2. Reconcile each environment's client names, allowed resources and role-to-scope mappings with owners and deployed configs. Collect metadata only. Include internal service tokens, manual CLI callers, scheduled jobs and consumers outside the visible repositories.
3. Compare sanitized gateway usage by route, grant/client where available and backend write activity over an agreed observation window. Ask owners to confirm infrequent jobs. Never collect bearer headers, token bodies, secrets or passwords.
4. Record the deployed user-service and platform revisions, active resource audiences and remaining user-ID dependencies. Keep undocumented consumers open until independently verified before retirement.
