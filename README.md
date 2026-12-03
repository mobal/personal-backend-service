# personal-backend-service

> Serverless blog backend built with FastAPI, deployed on AWS Lambda via Terraform

**Copyright 2024-2026 mobal**

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS B" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

---

## Overview

A production-grade personal blog backend. Posts are stored in **DynamoDB**, rendered from Markdown to HTML, and served via a **FastAPI** application running on **AWS Lambda** through **Mangum**. Attachments are stored in a private **S3** bucket and downloaded through stable API links that redirect to signed S3 URLs. API Gateway validates JWTs on mutation routes. FastAPI validates Cognito RS256 access tokens using cached JWKS, checks the app client, and requires the `posts-write` group for mutations.

---

## Tech Stack

| Category | Technology |
|---|---|
| Framework | FastAPI |
| Runtime | Python 3.15+ |
| API Adapter | Mangum (AWS Lambda + API Gateway V2) |
| Database | DynamoDB (single table, 3 GSIs) |
| Object Storage | S3 (private attachments, stable API download links) |
| Auth | Cognito access token (RS256 bearer) from the blog app client; `cognito:groups` authorizes |
| Markdown | python-markdown |
| Date/Time | Python stdlib `datetime` |
| Validation | Pydantic v2 (camelCase alias) |
| API Docs | OpenAPI 3.1 (auto-generated) |
| Lint / Format | Ruff |
| Type Checking | ty |
| Security | Bandit |
| CI | GitHub Actions (rstest, SonarQube, Bruno e2e) |
| Deployment | Terraform (AWS) |

---

## Architecture

```mermaid
flowchart TD
    subgraph Client["Client Layer"]
        A["Browser / curl / HTTP client"]
    end

    subgraph AWS["AWS"]
        B["API Gateway V2 (HTTP)"]
        C["Lambda (FastAPI via Mangum)"]
        D["DynamoDB - posts table"]
        E["S3 - attachments bucket"]
        F["SSM Parameter Store"]
    end

    subgraph Ext["External"]
        H["SFTP / SSH Server"]
    end

    A -->|HTTPS| B
    B -->|AWS_PROXY| C
    C -->|CRUD| D
    C -->|get/put| E
    C -->|SSH password| F
    C -->|publish .md| H
```

---

## API Endpoints

All routes are prefixed with `/api/v1`.

The RSS 2.0 feed is available at `/rss.xml`. It includes all published,
non-deleted posts, newest first, with each post's summary and its content
rendered as HTML (`content:encoded`). Set `BLOG_URL` so the items link to the
blog (`{BLOG_URL}/{postPath}`); without it they link to this API.

### Posts

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/posts` | `posts-write` group | Create a new post |
| GET | `/posts` | No | List published posts (paginated) |
| GET | `/posts/{uuid}` | Optional JWT | Get post by UUID (`posts-read` or `posts-write` group also permits drafts and scheduled posts) |
| PUT | `/posts/{uuid}` | `posts-write` group | Update post |
| POST | `/posts/{uuid}/publish` | `posts-write` group | Write post Markdown to the remote blog server |
| DELETE | `/posts/{uuid}` | `posts-write` group | Soft-delete post, then remove its attachment files (S3) and published file (blog server) |
| GET | `/posts/archive` | No | Archive grouped by year-month |
| GET | `/posts/{year}/{month}/{day}/{slug}` | No | Get post by date path + slug |

---

## API Documentation (OpenAPI)

The FastAPI app serves an auto-generated OpenAPI 3.1 document describing
every endpoint:

| Path | What |
|---|---|
| `/openapi.json` | Machine-readable schema (JSON) |
| `/docs` | Interactive Swagger UI |
| `/redoc` | ReDoc UI |

The schema is enriched with:

- **App metadata** - title, version, Apache-2.0 license and the API
  conventions (camelCase JSON, error envelope, correlation header) in the
  top-level `description`.
- **Tag groups** - `posts`, `attachments`, and `system` (`/health`).
- **Authentication** - protected operations declare the `HTTPBearer`
  security scheme (`Authorization: Bearer <token>`),
  documented under `components.securitySchemes`.
- **Error responses** use `ErrorResponse` or `ValidationErrorResponse` when FastAPI
  handles the request. The API Gateway JWT authorizer can return its own 401
  or 403 on mutations before FastAPI runs. Those responses can have a different
  body and omit `X-Correlation-ID`.
- **Descriptions & examples** - per-operation summaries, path/query
  parameter examples, and full-body request examples on `CreatePost`,
  `UpdatePost` and `CreateAttachment`.

To inspect or export the schema while developing:

```bash
uv run uvicorn app.api_handler:app --port 8080   # terminal 1
curl -s http://localhost:8080/openapi.json | jq . > openapi.json
```

The paths above are served wherever the app runs - local uvicorn as well as
the Lambda/API Gateway deployment.

---

### Attachments

Nested under posts: `/posts/{postUuid}/attachments`

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `` | `posts-write` group | Add attachment (base64) |
| GET | `` | Optional JWT | List attachments |
| GET | `/{attachmentUuid}` | Optional JWT | Get attachment metadata |
| GET | `/{attachmentUuid}/download` | Optional JWT | Redirect to a fresh signed S3 URL |

Attachment metadata in published post responses contains a stable API-relative `url`, such as `/api/v1/posts/{postUuid}/attachments/{attachmentUuid}/download`. Resolve it against the API origin when the frontend is hosted elsewhere. The download endpoint returns an uncached redirect to a freshly signed S3 URL; the stable link does not expire. The S3 bucket and its object listing remain private.

## Posting and publishing

Posting and publishing are separate operations. A post is first saved as a
Markdown document in DynamoDB. The optional `publishedAt` field is then used
to decide whether it belongs in public results, while the publisher sends the
raw Markdown to the blog server over SSHFS/SFTP.

```mermaid
flowchart LR
    A["Author"] -->|"POST /api/v1/posts\nJWT required"| B["Draft post\nDynamoDB"]
    B -->|"PUT /api/v1/posts/{uuid}\nset publishedAt"| C["Scheduled post"]
    C -->|"when publishedAt is in the past"| D["PublisherService"]
    D -->|"write {post.id}.md"| E["Remote blog server\nSSHFS/SFTP"]
    B -->|"public API reads"| F["FastAPI\nHTML-rendered Markdown"]
    C -->|"public API reads"| F
```

### Create a post

`POST /api/v1/posts` requires a JWT and creates a DynamoDB item. Omit
`publishedAt` (or send `null`) for a draft. The response is `201 Created` with
the new UUID in the `Location` header and no response body.

```bash
curl -i -X POST "$API_URL/api/v1/posts" \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  --data @post.json
```

The request body uses camelCase JSON. The Markdown remains unrendered in
storage; reads convert it to sanitized HTML.

Changing a title also regenerates the slug and date-based `postPath` from the
original creation date. Clients should treat the resulting public URL as
changed after a title update.

### Schedule or publish a post

`PUT /api/v1/posts/{uuid}` is a partial update. Set `publishedAt` to an ISO
8601 timestamp to schedule a post, or to a timestamp in the past to make it
eligible for publishing:

```bash
curl -i -X PUT "$API_URL/api/v1/posts/$POST_ID" \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  --data '{"publishedAt":"2026-09-12T09:00:00+00:00"}'
```

The implemented `PublisherService.publish(post_id)` performs this final
step:

```mermaid
sequenceDiagram
    participant T as Trigger (not wired)
    participant P as PublisherService
    participant D as DynamoDB
    participant R as Remote blog server

    T->>P: publish(post UUID)
    P->>D: load post
    D-->>P: raw Markdown + publishedAt
    alt publishedAt is in the past
        P->>R: write SSH_ROOT_PATH/{uuid}.md
        R-->>P: success or SSH/OSError
    else draft or future schedule
        P-->>T: no file written
    end
```

Each due publish attempt records `publishStatus` (`publishing`, `published`,
or `failed`), `publishAttemptedAt`, and `publishError` on the DynamoDB item.
The remote filename is deterministic (`{post.id}.md`), so retrying a failed
publish safely overwrites the same document instead of creating duplicates.

`POST /api/v1/posts/{uuid}/publish` is the explicit authenticated publish
trigger. Updating `publishedAt` controls public visibility; it does not itself
perform the remote write. A scheduler or deployment workflow can call this
endpoint for due posts if automatic publication is required.

### Publishing status and public-read behavior

| Operation | Current behavior |
|---|---|
| `GET /posts` | Includes non-deleted posts whose `publishedAt` is in the past, newest first across pages, up to 100 per page (follow `exclusiveStartKey` for more) |
| `GET /posts/archive` | Groups non-deleted posts whose `publishedAt` is in the past |
| Date/slug reads | Return only non-deleted posts whose `publishedAt` is in the past |
| UUID reads (post and its attachments) | Anonymous: only non-deleted posts whose `publishedAt` is in the past. With a valid access token whose `cognito:groups` contains `posts-read` or `posts-write`: also drafts and scheduled posts, so the `Location` of a new post can be read back. A token that is sent but invalid is rejected with 403. |
| Remote publication | Writes raw Markdown through the authenticated publish endpoint |

The API treats a post as public only when its publication timestamp is due.
Sending `publishedAt: null` through `PUT /posts/{uuid}` returns it to draft
status.

---

## Data Model

```mermaid
erDiagram
    Post {
        string id PK
        string author
        string title
        string content
        string post_path
        string slug
        list tags
        object meta
        string created_at
        string published_at
        string updated_at
        string deleted_at
        list attachments
    }
    Meta {
        string category
        string description
        string language
        list keywords
        string title
    }
    Attachment {
        string id
        string bucket
        int content_length
        string description
        string display_name
        string mime_type
        string name
    }

    Post ||--o{ Attachment : embeds
    Post ||--|| Meta : embeds
```

**DynamoDB table**: `{stage}-posts`
- Hash key: `id` (UUID)
- GSI `PostPathIndex` on `post_path`
- GSI `TitleIndex` on `title`
- GSI `CreatedAtIndex` on `created_at`

**Soft-delete pattern**: Posts with a non-null `deleted_at` are excluded from all queries. Deleting a post also removes its S3 attachment objects and the published `{id}.md` file on the blog server, best effort: a failure there is logged and does not fail the request (the item itself stays in the table).

Post writes reserve new titles and permalink paths in the same DynamoDB transaction as the post update. Existing posts are still checked through their indexes. Renames and soft-deletes release the corresponding reservations. Deploy the same writer version for all callers during cutover so each write honors those reservations.

**Permalinks** use the publication date when set and the creation date for an undated draft. A date or title edit can change the path before publication. Editing a currently public post preserves its slug and path, including existing URLs created by earlier versions.

---

## Settings (Environment Variables)

Configuration values sourced from env vars. AWS credentials are not application settings: boto3 resolves them from its default chain (the Lambda execution role in production, `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` for local runs).

| Variable | Example |
|---|---|
| `APP_NAME` | personal-backend-service |
| `ATTACHMENTS_BUCKET_NAME` | dev-attachments-xxxxx |
| `AWS_DEFAULT_REGION` | eu-central-1 |
| `BLOG_URL` | `https://blog.example.com` (optional: base URL the feed links to) |
| `BLOG_TITLE` / `BLOG_DESCRIPTION` | Feed title and description (optional, default `Personal Backend Service` / `Published articles`) |
| `DEBUG` | true/false |
| `COGNITO_ISSUER` / `COGNITO_JWKS_URL` | Trusted issuer and JWKS URL from the environment’s pool |
| `COGNITO_CLIENT_ID` | Public app client ID for the blog API |
| `SSH_HOST` / `SSH_USERNAME` / `SSH_ROOT_PATH` | Optional SFTP publish target |
| `SSH_KNOWN_HOSTS` | `blog.example.com ssh-ed25519 AAAA...` (required when SFTP is configured in production) |
| `SSH_PASSWORD_SSM_PARAM_NAME` | `/dev/personal-backend-service/ssh/password` |
| `STAGE` | dev |

Set the production Terragrunt input `ssh_known_hosts` to the publish target's verified public host key in OpenSSH `known_hosts` format. Obtain the key from the server administrator or compare its fingerprint with the one shown in the server console. For `prod` and `production`, when an SFTP host is configured, both the infrastructure plan and application startup require this input. Other stages allow it to be empty, which disables SFTP host verification.

Provision the SFTP password as an SSM Parameter Store `SecureString` at the configured parameter name outside Terraform, using the AWS managed `aws/ssm` key. Lambda receives only the parameter name for the password; do not put the password in `.tfvars` or Lambda environment variables. When an SFTP host is configured, the Lambda role can read only that SSM parameter. The default name is `/{stage}/{app_name}/ssh/password` and the Terraform input `ssh_password_ssm_param_name` overrides it. If you use a customer-managed KMS key, grant `kms:Decrypt` on that exact key and allow the Lambda role in its key policy. After deploying the migration, rotate the SFTP account password and update the parameter to invalidate the credential that may remain in older Terraform state snapshots. Password lookups are cached for at most 60 seconds per warm Lambda process. For deployments without SFTP, leave the SSH settings unset. The publish endpoint returns 503 with an explicit configuration message.

---

## Middleware

`CorrelationIdMiddleware` injects an `X-Correlation-ID` header from the request, AWS request ID, or a new UUID. The service does not apply geographic restrictions or application-level rate limiting.

Error responses use a standard `ErrorResponse` shape: `{ status, id, message }`.

---

## Terraform Infrastructure

| Resource | Description |
|---|---|
| `aws_apigatewayv2_api` | HTTP API Gateway |
| `aws_lambda_function` | FastAPI handler (Python 3.15, 768 MB, 15 s timeout) |
| `aws_lambda_layer_version` | Dependencies layer (built via Docker) |
| `aws_dynamodb_table` | Posts table with 3 GSIs |
| `aws_s3_bucket` | Private attachments bucket with public access blocked |
| `aws_cloudwatch_log_group` | Lambda logs retained for 7 days |
| `aws_iam_role` / `aws_iam_policy` | Scoped Lambda IAM for DynamoDB, SSM, S3, and CloudWatch logs |
| `aws_lambda_permission` | API Gateway invoke permission |

Production (`stage = "prod"` or `"production"`) enables DynamoDB deletion protection. Point-in-time recovery is enabled by default for the posts table and incurs DynamoDB backup charges. Set `enable_pitr = false` in environments that can do without this recovery option.

The HTTP API stage defaults to a burst of 20 requests and a sustained rate of 10 requests per second. Adjust `throttling_burst_limit` and `throttling_rate_limit` per environment. Both must be at least 1, and the burst must be an integer.

Lambda logs use CloudWatch Logs' default encryption at rest and are retained for `log_retention_days` (7 days by default). Custom KMS keys, API Gateway access-log ingestion, alarms, and custom metrics are omitted to keep recurring costs low. API Gateway access logging can be enabled later if operational needs justify the ingestion and retention costs.

Python 3.15 became generally available for AWS Lambda Event Functions on November 20, 2026. [AWS announcement](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-lambda-python-315/)

The Lambda artifacts are built inside the versioned `public.ecr.aws/lambda/python:3.15.2026.11.11.16` base image, using the same interpreter version as the function. The image has no `zip` binary, so `scripts/zip_directory.py` assembles the archives. Build scripts install pinned uv `0.13.10`. The locked runtime layer includes boto3 and aws-lambda-powertools, while tests and typing tools remain development-only. `make build` checks ZIP size and required imports, then imports `app.api_handler` from the exact assembled API ZIP and dependency layer using Python 3.15.

---

## CI/CD Pipeline (GitHub Actions)

`.github/workflows/ci.yml` runs on every push. The `build-and-test` job
mirrors the Makefile targets; the `bruno` job (needs `build-and-test`)
replays the Docker end-to-end suite, and a separate infrastructure job checks
OpenTofu formatting/validation and TFLint.

```mermaid
flowchart LR
    A["Checkout"] --> B["Setup Python 3.15"]
    B --> C["Install uv"]
    C --> D["uv sync --locked"]
    D --> E["Bandit"]
    E --> F["ruff check + format"]
    F --> G["rstest + coverage XML"]
    G --> H["SonarQube scan"]
    H --> I["docker compose e2e (Bruno)"]
```

Stages (`build-and-test`):
- **Bandit** (high severity, high confidence)
- **ruff** (lint + format check)
- **rstest** (pytest-compatible runner, parallel; branch coverage; XML report uploaded to Codecov/SonarQube)
- **SonarQube** (Python analysis + coverage)

Docker end-to-end (`bruno` job):
- Builds the app image and the AWS Emulator image (DynamoDB, SSM, S3) and starts
  both; the app seeds the emulator with `scripts/init_emulator.py` on start
- Gates on the app's healthcheck and runs the Bruno
  collection in `bruno/collections/personal-backend-service/` with the Bruno CLI, inside the emulator's network namespace (`/health`, post CRUD, archive, auth failures,
  attachments)

---

## Quick Start

```bash
# Install dependencies
uv sync

# Run locally with the Cognito settings configured (hot-reload)
uv run uvicorn app.api_handler:app --reload --port 8080

# Run tests with rstest (parallel by default)
uv run rstest

# Unit tests only
uv run rstest tests/unit

# Integration tests only
uv run rstest tests/integration

# Run the suite with branch coverage
make test

# Lint
uv run ruff check app/ tests/

# Format
uv run ruff format --check app/ tests/

# Type check
uv run ty check

# Security scan
uv run bandit --severity-level high --confidence-level high -r app/
```

### Running locally with AWS Emulator

The app uses Cognito, DynamoDB, S3 and SSM, which [AWS Emulator](https://docs.aws.amazon.com/emulator/latest/userguide/)
(CC0, runs in Docker) provides. AWS publishes no prebuilt image, so compose builds
`docker/aws-emulator/Dockerfile` (the documented recipe, installing `LTS/latest`, which AWS
updates daily and offers no versioned URL for; rebuild with `--no-cache` to pick up a
new build, and CI logs the version it ran against). On ARM, build with `--build-arg EMULATOR_RPM=aws-emulator-aarch64.rpm`.
State is kept in memory: stopping the emulator wipes it.

The emulator only serves HTTPS and its self-signed certificate is valid for `localhost`
and `127.0.0.1` only. `docker-compose.yml` therefore starts the emulator and the app
together, with the app in the emulator's network namespace so it can reach the
endpoint as `https://127.0.0.1:9297`:

```bash
docker compose up -d --build --wait app
curl localhost:8080/health

# Run the ordered scenarios against the local stack.
./scripts/run_bruno.sh

docker compose down -v
```

The app is published through the `emulator` service (`http://localhost:8080`; from other
containers `http://emulator:8080`).

To run the app on the host instead (for example with `--reload`), start AWS Emulator
and seed it by hand:

```bash
docker compose up -d --build --wait emulator

export AWS_ENDPOINT_URL=https://127.0.0.1:9297
export AWS_CA_BUNDLE="$(mktemp)"
docker compose cp emulator:/home/emulator/.aws/emulator/9297/ca.pem "$AWS_CA_BUNDLE"
export AWS_DEFAULT_REGION=eu-central-1 AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
export STAGE=e2e APP_NAME=personal-backend-service ATTACHMENTS_BUCKET_NAME=attachments
export DEBUG=true
export SSH_HOST=localhost SSH_USERNAME=ci SSH_ROOT_PATH=/root
export SSH_PASSWORD_SSM_PARAM_NAME=/e2e/personal-backend-service/ssh/password

uv run python -m scripts.init_emulator   # table, bucket and SSM parameters
cognito_config="$(mktemp)"
uv run python -m scripts.cognito_emulator > "$cognito_config"
SSL_CERT_FILE="$AWS_CA_BUNDLE" uv run uvicorn app.api_handler:app --env-file "$cognito_config" --reload --port 8080
```

Notes:
- Emulator health: `curl --cacert "$AWS_CA_BUNDLE" https://127.0.0.1:9297/__admin/health` returns `ok`.
- After restarting the emulator, seed it again and restart the app (new CA, empty state).
- The local seed scripts use `AWS_ENDPOINT_URL`. Cognito seeding accepts loopback endpoints, including custom ports. The backend trusts the generated emulator CA for JWKS. Bruno uses the same CA for presigned S3 downloads.

### API tests with Bruno

Open `bruno/` as a workspace in Bruno, or run `make e2e` from the repository root.
The collection covers health, post CRUD, archive, RSS, authentication, and attachments.
It follows [Bruno’s workspace layout](https://docs.usebruno.com/get-started/bruno-basics/create-a-workspace).

```text
bruno/
├── workspace.yml
└── collections/
    └── personal-backend-service/
        ├── opencollection.yml
        ├── environments/e2e.yml
        ├── health/
        ├── posts/
        └── attachments/
```

- Requests share state (`postId`, `attachmentId`, ...) through runtime variables, so run a
  whole folder, or the whole collection with `-r`, in order.
- The runner provisions temporary reader and writer identities in AWS Emulator and obtains their group memberships. It writes those memberships into the `cognito:groups` claim, as Cognito does, and signs local test fixtures with a fresh RSA key. The backend fetches the public JWKS through emulator HTTPS and validates the real signatures and claims. Bruno exercises reader and writer access and rejects ID, expired and wrong-client tokens. The local emulator does not serve the browser authorization flow, so [staging smoke tests](docs/cognito-smoke-test.md) cover Cognito issuance and API Gateway enforcement.
- To run against a different backend, select `baseUrl` in Bruno or pass `--env-var baseUrl=...` to the CLI. Public requests can run without a session. For authenticated requests, supply a writer token in `BLOG_ACCESS_TOKEN` and a reader token in `BLOG_READER_ACCESS_TOKEN`. Supply `BLOG_EXPIRED_TOKEN`, `BLOG_ID_TOKEN`, and `BLOG_WRONG_CLIENT_TOKEN` to run the corresponding rejection cases.
- The collection's mutation error assertions use FastAPI responses. Use the [staging procedure](docs/cognito-smoke-test.md) to verify API Gateway's own authorization errors.
- "Get attachment download — redirect" turns redirect following off to assert the 302;
  the next request downloads the presigned URL.
- The Docker image is pinned (`usebruno/cli:4.4.0`). Bump it deliberately, and re-run the
  collection when you do.

---

## Makefile

Run `make` or `make help` to list the targets (help is the default goal).

| Target | Description |
|---|---|
| `help` | List the targets with their descriptions (default goal) |
| `install` | `uv sync` |
| `format` | `ruff format app/ tests/` (rewrites files) |
| `format-check` | `ruff format --check`, no changes |
| `lint` | `ruff check app/ tests/`, no changes |
| `fix` | `ruff format` plus `ruff check --fix` |
| `ty` | Static type check |
| `bandit` | Security scan |
| `tflint` | Terraform lint (`infrastructure/`) |
| `check` | bandit + format-check + lint + ty + test, like CI, without changing files |
| `test` | rstest (parallel) with branch coverage (DynamoDB/SSM/S3 via moto); `TESTS=tests/unit` narrows it |
| `test-fast` | rstest in parallel, no coverage |
| `up` / `down` | Start / stop the AWS Emulator and the app with docker compose |
| `e2e` | `up`, then run the Bruno collection against the stack |
| `build` | Build Lambda deployment package + layer (Docker) |
| `build-layer` / `build-lambda` | Build only the layer / only the API ZIP |
| `upload-layer` / `upload-api` | Upload the built ZIPs to the artifacts bucket (AWS credentials) |
| `clean` | Remove test, coverage and linter caches (`dist/` is kept) |

---

## Project Structure

```
app/
├── api_handler.py          # FastAPI app, Mangum handler, error handlers
├── dependencies.py         # DI providers (services, repositories, JWT)
├── settings.py             # Pydantic settings (env vars + SSM secrets)
├── jwt_bearer.py           # JWT auth (Authorization bearer header)
├── middlewares.py          # Correlation ID
├── exceptions.py           # PostNotFoundException, AttachmentNotFoundException, etc.
├── api/
│   └── v1/
│       ├── api.py          # /api/v1 router mount (posts, attachments)
│       └── routers/
│           ├── posts_router.py        # 8 post endpoints (OpenAPI annotated)
│           └── attachments_router.py  # 4 attachment endpoints (OpenAPI annotated)
├── models/
│   ├── auth.py             # Cognito access token claims
│   ├── post.py             # Post, Attachment, Meta models
│   ├── response.py         # API envelope models (Post, Page, ErrorResponse)
│   └── camel_model.py      # CamelCase alias generator
├── schemas/
│   ├── post_schema.py      # CreatePost, UpdatePost (descriptions + examples)
│   └── attachment_schema.py # CreateAttachment (descriptions + examples)
├── services/
│   ├── post_service.py         # Business logic (CRUD, archive, markdown)
│   ├── attachment_service.py   # S3 upload + post attachment link
│   ├── publisher_service.py    # SFTP publish via SSHFS
│   ├── s3_storage_service.py   # S3 CRUD wrapper
│   └── sshfs_storage_service.py# SSHFS storage wrapper
└── repositories/
    └── post_repository.py  # DynamoDB data access

tests/
├── unit/
│   ├── service/            # Unit tests per service
│   ├── repository/         # PostRepository tests
│   └── test_auth.py        # JWT auth tests
└── integration/
    ├── test_posts_api.py
    └── test_attachments_api.py

terraform/*.tf              # Infra: API Gateway, Lambda, DynamoDB, S3, IAM

.github/workflows/ci.yml    # CI: Bandit, Ruff, rstest, SonarQube, Bruno e2e
bruno/                      # Bruno workspace and e2e collection
scripts/                    # emulator seeding, Lambda build/packaging
```

---

## Key Design Decisions

- **Markdown rendering on read** - Content is stored as Markdown and rendered to HTML only when fetched. This keeps raw source available for SFTP publishing.
- **CamelCase API** - Pydantic `alias_generator=to_camel` lets Python use snake_case internally while exposing camelCase JSON.
- **Embedded attachments** - Attachments are stored as a list within the Post DynamoDB item (no separate table).
- **Soft-delete** - `deleted_at` timestamp; deleted posts are filtered out via DynamoDB `FilterExpression`.
- **SFTP publisher** - `PublisherService` uses `sshfs` to write `.md` files to a remote server after their `published_at` is in the past.
- **Cognito public keys** - FastAPI validates the access token locally using the configured issuer, public app client and cached JWKS. Cognito binds access tokens to the app client through `client_id`; `aud` is not required. Membership in the `posts-write` group (from the `cognito:groups` claim) permits mutations and private reads, and `posts-read` permits private reads. See [Cognito architecture and deployment](docs/adr-cognito.md).
