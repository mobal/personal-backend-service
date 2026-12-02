#!/usr/bin/env bash
set -euo pipefail

BLOG_TEST_SESSION=$(docker compose exec -T app uv run --frozen --no-sync python -m scripts.bruno_session)
export BLOG_TEST_SESSION
emulator_id=$(docker compose ps -q emulator)
docker run --rm --network "container:$emulator_id" \
  --volumes-from "$emulator_id:ro" \
  -e NODE_EXTRA_CA_CERTS=/home/emulator/.aws/emulator/9297/ca.pem \
  -e BLOG_TEST_SESSION -v "$PWD/bruno/collections/personal-backend-service:/bruno:ro" \
  "${BRUNO_IMAGE:-usebruno/cli:4.4.0}" run --env e2e -r
