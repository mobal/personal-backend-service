from unittest.mock import Mock

import pytest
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


def test_interleaved_bruno_runs_use_separate_users(monkeypatch):
    users = {}
    cognito = Mock()
    cognito.admin_set_user_password.side_effect = lambda Username, Password, **_: (
        users.update({Username: Password})
    )
    cognito.admin_delete_user.side_effect = lambda Username, **_: users.pop(Username)

    def sign_in(AuthParameters, **_):
        assert users[AuthParameters["USERNAME"]] == AuthParameters["PASSWORD"]
        return {
            "AuthenticationResult": {
                "ExpiresIn": 300,
                "AccessToken": "access-fixture",
                "RefreshToken": "refresh-fixture",
                "IdToken": "id-fixture",
            }
        }

    cognito.initiate_auth.side_effect = sign_in
    monkeypatch.setattr(bruno_session, "configure_pool", lambda _: ("pool", "client"))
    monkeypatch.setattr(bruno_session, "configure_client", lambda *_: "other-client")
    other_sessions = []

    def start_second_run(_seconds):
        monkeypatch.setattr(bruno_session.time, "sleep", lambda _: None)
        other_sessions.append(bruno_session.prepare_session(cognito))

    monkeypatch.setattr(bruno_session.time, "sleep", start_second_run)
    first = bruno_session.prepare_session(cognito)
    second = other_sessions[0]
    assert first["username"] != second["username"]
    bruno_session.delete_user(cognito, first["poolId"], first["username"])
    assert list(users) == [second["username"]]
