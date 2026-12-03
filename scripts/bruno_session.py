"""Prepare and clean up short-lived, Compose-only Bruno test tokens."""

import json
import os
import sys
import time
from uuid import uuid4

import jwt
from scripts.cognito_emulator import (
    KEY_ID,
    SIGNING_KEY,
    _cognito,
    configure_pool,
    fixture_issuer,
)

from app.cognito_token_generation import handler


def delete_users(cognito, pool_id: str, usernames: list[str]) -> None:
    for username in usernames:
        try:
            cognito.admin_delete_user(UserPoolId=pool_id, Username=username)
        except cognito.exceptions.UserNotFoundException:
            pass


def prepare_session(cognito) -> dict:
    pool_id, client_id = configure_pool(cognito)
    private_key = SIGNING_KEY.read_bytes()
    audience = f"https://{os.environ['STAGE']}-{os.environ['APP_NAME']}"
    os.environ["COGNITO_RESOURCE_AUDIENCE"] = audience
    usernames = []

    def make_claims(group: str) -> dict:
        username = f"bruno-{uuid4().hex}@example.test"
        usernames.append(username)
        user = cognito.admin_create_user(
            UserPoolId=pool_id, Username=username, MessageAction="SUPPRESS"
        )["User"]
        cognito.admin_add_user_to_group(
            UserPoolId=pool_id, Username=username, GroupName=group
        )
        groups = cognito.admin_list_groups_for_user(
            UserPoolId=pool_id, Username=username
        )["Groups"]
        requested_scopes = [
            "openid",
            f"{audience}/posts:read",
            f"{audience}/posts:write",
        ]
        event = handler(
            {
                "version": "2",
                "request": {
                    "scopes": requested_scopes,
                    "groupConfiguration": {
                        "groupsToOverride": [item["GroupName"] for item in groups]
                    },
                },
            },
            None,
        )
        suppressed = event["response"]["claimsAndScopeOverrideDetails"][
            "accessTokenGeneration"
        ]["scopesToSuppress"]
        now = int(time.time())
        return {
            "iss": fixture_issuer(cognito, pool_id),
            "aud": audience,
            "client_id": client_id,
            "token_use": "access",
            "sub": next(
                attr["Value"] for attr in user["Attributes"] if attr["Name"] == "sub"
            ),
            "jti": str(uuid4()),
            "iat": now,
            "exp": now + 900,
            "scope": " ".join(
                scope for scope in requested_scopes if scope not in suppressed
            ),
        }

    def sign(claims: dict, **overrides) -> str:
        return jwt.encode(
            claims | overrides, private_key, algorithm="RS256", headers={"kid": KEY_ID}
        )

    try:
        writer = make_claims("posts-write")
        reader = make_claims("posts-read")
        return {
            "poolId": pool_id,
            "usernames": usernames,
            "accessToken": sign(writer),
            "readerToken": sign(reader),
            "adminIdToken": sign(writer, token_use="id", aud=client_id),
            "expiredToken": sign(
                writer, iat=writer["iat"] - 901, exp=writer["iat"] - 1
            ),
            "wrongClientToken": sign(writer, client_id="other-client"),
        }
    except Exception, KeyboardInterrupt:
        delete_users(cognito, pool_id, usernames)
        raise


def main() -> None:
    cognito = _cognito()
    if sys.argv[1:] == ["--cleanup"]:
        session = json.load(sys.stdin)
        delete_users(cognito, session["poolId"], session["usernames"])
    else:
        print(json.dumps(prepare_session(cognito)))


if __name__ == "__main__":
    main()
