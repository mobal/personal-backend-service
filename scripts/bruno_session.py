"""Prepare and clean up the local Cognito session used by Bruno."""

import json
import secrets
import sys
import time
from uuid import uuid4

from scripts.cognito_emulator import _cognito, configure_client, configure_pool


def delete_user(cognito, pool_id: str, username: str) -> None:
    try:
        cognito.admin_delete_user(UserPoolId=pool_id, Username=username)
    except cognito.exceptions.UserNotFoundException:
        return


def prepare_session(cognito) -> dict[str, str]:
    pool_id, client_id = configure_pool(cognito)
    other_client_id = configure_client(cognito, pool_id, "bruno-other")
    username = f"bruno-{uuid4().hex}@example.test"
    cognito.admin_create_user(
        UserPoolId=pool_id, Username=username, MessageAction="SUPPRESS"
    )
    try:
        password = f"Aa1!{secrets.token_urlsafe(32)}"
        cognito.admin_set_user_password(
            UserPoolId=pool_id, Username=username, Password=password, Permanent=True
        )
        auth_parameters = {"USERNAME": username, "PASSWORD": password}

        def sign_in(client: str):
            return cognito.initiate_auth(
                ClientId=client,
                AuthFlow="USER_PASSWORD_AUTH",
                AuthParameters=auth_parameters,
            )["AuthenticationResult"]

        expired = sign_in(client_id)
        time.sleep(expired["ExpiresIn"] + 1)
        result = sign_in(client_id)
        other = sign_in(other_client_id)
        return {
            "endpoint": cognito.meta.endpoint_url,
            "poolId": pool_id,
            "username": username,
            "clientId": client_id,
            "refreshToken": result["RefreshToken"],
            "adminIdToken": result["IdToken"],
            "expiredToken": expired["AccessToken"],
            "wrongClientToken": other["AccessToken"],
        }
    except Exception, KeyboardInterrupt:
        delete_user(cognito, pool_id, username)
        raise


def main() -> None:
    cognito = _cognito()
    if sys.argv[1:] == ["--cleanup"]:
        session = json.load(sys.stdin)
        delete_user(cognito, session["poolId"], session["username"])
    else:
        print(json.dumps(prepare_session(cognito)))


if __name__ == "__main__":
    main()
