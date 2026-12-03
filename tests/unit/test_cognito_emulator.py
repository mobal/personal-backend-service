from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from scripts import bruno_session, cognito_emulator


def test_cognito_uses_the_configured_loopback_endpoint(monkeypatch):
    create_client = Mock()
    monkeypatch.setattr(cognito_emulator.boto3, "client", create_client)
    monkeypatch.setenv("AWS_ENDPOINT_URL", "https://localhost:10397/")
    monkeypatch.setenv("AWS_CA_BUNDLE", "/test/ca.pem")

    cognito_emulator._cognito()

    assert create_client.call_args.kwargs["endpoint_url"] == "https://localhost:10397"
    assert create_client.call_args.kwargs["verify"] == "/test/ca.pem"


def test_cognito_seeding_rejects_nonlocal_endpoints(monkeypatch):
    create_client = Mock()
    monkeypatch.setattr(cognito_emulator.boto3, "client", create_client)
    monkeypatch.setenv("AWS_ENDPOINT_URL", "https://example.test")

    with pytest.raises(ValueError, match="loopback emulator URL"):
        cognito_emulator._cognito()

    create_client.assert_not_called()


def test_interleaved_bruno_runs_use_separate_users(monkeypatch, tmp_path, rsa_key):
    users = {}
    cognito = Mock()
    cognito.meta.endpoint_url = "https://127.0.0.1:9297"

    def create_user(Username, **_):
        users[Username] = []
        return {"User": {"Attributes": [{"Name": "sub", "Value": Username}]}}

    cognito.admin_create_user.side_effect = create_user
    cognito.admin_add_user_to_group.side_effect = lambda Username, GroupName, **_: (
        users[Username].append({"GroupName": GroupName})
    )
    cognito.admin_list_groups_for_user.side_effect = lambda Username, **_: {
        "Groups": users[Username]
    }
    cognito.admin_delete_user.side_effect = lambda Username, **_: users.pop(Username)
    monkeypatch.setattr(bruno_session, "configure_pool", lambda _: ("pool", "client"))
    key_file = tmp_path / "key.pem"
    key_file.write_bytes(
        rsa_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    monkeypatch.setattr(bruno_session, "SIGNING_KEY", key_file)
    monkeypatch.delenv("COGNITO_RESOURCE_AUDIENCE", raising=False)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(bruno_session.prepare_session, (cognito, cognito))

    assert len(set(first["usernames"] + second["usernames"])) == 4
    bruno_session.delete_users(cognito, first["poolId"], first["usernames"])
    assert set(users) == set(second["usernames"])

    def scopes(token):
        claims = jwt.decode(
            token,
            rsa_key.public_key(),
            algorithms=["RS256"],
            options={"verify_aud": False},
        )
        return claims["scope"].split()

    assert scopes(second["readerToken"]) == [
        "openid",
        "https://test-personal-backend-service/posts:read",
    ]
    assert scopes(second["accessToken"]) == [
        "openid",
        "https://test-personal-backend-service/posts:read",
        "https://test-personal-backend-service/posts:write",
    ]
