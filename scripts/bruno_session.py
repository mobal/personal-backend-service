"""Write local emulator sessions to the Bruno runner's private input."""

import json
import secrets

from scripts.cognito_emulator import ADMIN_GROUP, ENDPOINT, _cognito, configure_pool


def main() -> None:
    cognito = _cognito()
    pool_id, client_id = configure_pool(cognito)
    session = {"endpoint": ENDPOINT, "clientId": client_id}

    for identity in ("admin", "reader"):
        username = f"bruno-{identity}@example.test"
        try:
            cognito.admin_create_user(
                UserPoolId=pool_id, Username=username, MessageAction="SUPPRESS"
            )
        except cognito.exceptions.UsernameExistsException:
            pass

        password = f"Aa1!{secrets.token_urlsafe(32)}"
        cognito.admin_set_user_password(
            UserPoolId=pool_id, Username=username, Password=password, Permanent=True
        )
        if identity == "admin":
            cognito.admin_add_user_to_group(
                UserPoolId=pool_id, Username=username, GroupName=ADMIN_GROUP
            )
        result = cognito.initiate_auth(
            ClientId=client_id,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": username, "PASSWORD": password},
        )["AuthenticationResult"]
        session[identity] = result["RefreshToken"]
        if identity == "admin":
            session["adminIdToken"] = result["IdToken"]

    print(json.dumps(session))


if __name__ == "__main__":
    main()
