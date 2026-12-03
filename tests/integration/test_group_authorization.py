import asyncio

import jwt
import pytest
from mangum import Mangum
from tests.helpers.utils import generate_jwt_token

from app.api_handler import app
from app.dependencies import get_settings

POSTS = "/api/v1/posts"
POST_ID = "bfea30df-3aa2-4c99-ba30-45d7e337911d"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", POSTS),
        ("PUT", f"{POSTS}/{POST_ID}"),
        ("DELETE", f"{POSTS}/{POST_ID}"),
        ("POST", f"{POSTS}/{POST_ID}/publish"),
        ("POST", f"{POSTS}/{POST_ID}/attachments"),
    ],
)
@pytest.mark.parametrize("groups", [("posts-read",), (), ("posts-write-extra",)])
def test_mutations_require_the_writer_group(
    test_client, signing_key, user_dict, method, path, groups
):
    token, _ = generate_jwt_token(signing_key, user_dict, groups=groups)
    response = test_client.request(
        method, path, json={}, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403
    assert response.json()["message"] == "Insufficient permissions"


@pytest.mark.parametrize(
    ("scenario", "expected_status"),
    [
        ("authorized", 404),
        ("default-route", 403),
        ("wrong-route", 403),
        ("wrong-api", 403),
        ("no-context", 403),
        ("wrong-context-claims", 403),
        ("no-token", 403),
        ("reader-token", 403),
        ("wrong-client", 403),
    ],
)
def test_lambda_mutation_requires_authorized_route_and_matching_bearer(
    signing_key,
    user_dict,
    settings,
    patch_object,
    initialize_posts_table,
    scenario,
    expected_status,
):
    gateway_id = "blog-gateway"
    patch_object(get_settings(), "api_gateway_id", gateway_id)
    path = f"{POSTS}/{POST_ID}"
    route_key = f"DELETE {POSTS}/{{uuid}}"
    writer, _ = generate_jwt_token(signing_key, user_dict)
    claims = jwt.decode(writer, options={"verify_signature": False})
    bearer = writer
    if scenario == "default-route":
        route_key = "$default"
    elif scenario == "wrong-route":
        route_key = f"DELETE {POSTS}/other"
    elif scenario == "wrong-api":
        gateway_id = "other-gateway"
    elif scenario == "wrong-context-claims":
        claims["sub"] = "different-subject"
    elif scenario == "reader-token":
        bearer, _ = generate_jwt_token(signing_key, user_dict, groups=("posts-read",))
    elif scenario == "wrong-client":
        claims["client_id"] = "other-client"
        bearer = jwt.encode(
            claims, signing_key, algorithm="RS256", headers={"kid": "fixture"}
        )

    context = {
        "apiId": gateway_id,
        "http": {"sourceIp": "127.0.0.1", "path": path, "method": "DELETE"},
        "routeKey": route_key,
    }
    if scenario != "no-context":
        context["authorizer"] = {
            "jwt": {
                # API Gateway forwards every claim as a string; lists as "[a b]".
                "claims": {
                    name: f"[{' '.join(value)}]"
                    if isinstance(value, list)
                    else str(value)
                    for name, value in claims.items()
                },
            }
        }
    event = {"version": "2.0", "routeKey": route_key, "requestContext": context}
    if scenario != "no-token":
        event["headers"] = {"authorization": f"Bearer {bearer}"}

    # Mangum's synchronous entry point requires a current loop on this thread.
    async def invoke():
        return await asyncio.to_thread(call_lambda)

    def call_lambda():
        with asyncio.Runner() as runner:
            asyncio.set_event_loop(runner.get_loop())
            return Mangum(app, lifespan="off")(event, None)

    response = asyncio.run(invoke())
    assert response["statusCode"] == expected_status
    assert response["headers"]["x-correlation-id"]
