from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import jwt
import pytest
from fastapi import HTTPException, status
from fastapi.requests import Request

from app.jwt_bearer import JWTBearer
from app.models.auth import CognitoAccessToken
from app.settings import Settings

NOT_AUTHENTICATED = "Not authenticated"


@pytest.fixture
def empty_request() -> Mock:
    request = Mock()
    request.headers = {}
    return request


def generate_bearer_token(jwt_token: CognitoAccessToken, signing_key) -> str:
    return jwt.encode(
        jwt_token.model_dump(by_alias=True, exclude_none=True),
        signing_key,
        algorithm="RS256",
        headers={"kid": "fixture"},
    )


@pytest.fixture
def valid_request(
    empty_request: Mock, jwt_token: CognitoAccessToken, signing_key
) -> Mock:
    bearer_token = generate_bearer_token(jwt_token, signing_key)
    empty_request.headers = {
        "Authorization": f"Bearer {bearer_token}",
    }
    return empty_request


class TestJWTAuth:
    def test_fail_to_authorize_request_due_to_authorization_header_is_empty(
        self, empty_request: Mock, jwt_bearer: JWTBearer
    ):
        empty_request.headers = {"Authorization": ""}

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert excinfo.value.detail == NOT_AUTHENTICATED
        assert status.HTTP_403_FORBIDDEN == excinfo.value.status_code

    def test_fail_to_authorize_request_due_to_authorization_header_is_missing(
        self, empty_request: Mock, jwt_bearer: JWTBearer
    ):
        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert excinfo.value.detail == NOT_AUTHENTICATED
        assert status.HTTP_403_FORBIDDEN == excinfo.value.status_code

    def test_fail_to_authorize_request_due_to_bearer_token_is_invalid(
        self,
        empty_request: Mock,
        jwt_bearer: JWTBearer,
        caplog: pytest.LogCaptureFixture,
    ):
        submitted_token = "submitted-secret-token-value"
        empty_request.headers = {"Authorization": f"Bearer {submitted_token}"}

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert excinfo.value.detail == NOT_AUTHENTICATED
        assert status.HTTP_403_FORBIDDEN == excinfo.value.status_code
        assert "Invalid authentication token" in caplog.text
        assert submitted_token not in caplog.text

    @pytest.mark.parametrize(
        "claim", ["exp", "iat", "sub", "iss", "jti", "client_id", "token_use"]
    )
    def test_fail_to_authorize_request_when_required_claim_is_missing(
        self,
        claim: str,
        empty_request: Mock,
        jwt_bearer: JWTBearer,
        jwt_token: CognitoAccessToken,
        signing_key,
    ):
        payload = jwt_token.model_dump(by_alias=True, exclude_none=True)
        payload.pop(claim)
        token = jwt.encode(
            payload, signing_key, algorithm="RS256", headers={"kid": "fixture"}
        )
        empty_request.headers = {"Authorization": f"Bearer {token}"}

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert excinfo.value.status_code == status.HTTP_403_FORBIDDEN
        assert excinfo.value.detail == NOT_AUTHENTICATED

    def test_fail_to_authorize_request_due_to_invalid_token_without_auto_error(
        self, empty_request: Mock
    ):
        empty_request.headers = {"Authorization": "Bearer asdf"}

        jwt_bearer = JWTBearer(
            Settings(),
            auto_error=False,
        )

        result = jwt_bearer(empty_request)
        assert result is None

    def test_fail_to_authorize_request_due_to_bearer_token_is_missing(
        self, empty_request: Mock, jwt_bearer: JWTBearer
    ):
        empty_request.headers = {"Authorization": "Bearer "}

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert excinfo.value.detail == NOT_AUTHENTICATED
        assert status.HTTP_403_FORBIDDEN == excinfo.value.status_code

    def test_fail_to_authorize_request_due_to_token_is_missing_without_auto_error(
        self, empty_request: Mock
    ):
        empty_request.headers = {"Authorization": "Bearer "}
        jwt_bearer = JWTBearer(
            Settings(),
            auto_error=False,
        )

        assert jwt_bearer(empty_request) is None

    def test_fail_to_authorize_request_due_to_invalid_scheme(
        self,
        empty_request,
        jwt_bearer: JWTBearer,
        jwt_token: CognitoAccessToken,
        signing_key,
    ):
        bearer_token = generate_bearer_token(jwt_token, signing_key)
        empty_request.headers = {
            "Authorization": f"Bear {bearer_token}",
        }

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert excinfo.typename == HTTPException.__name__
        assert excinfo.value.status_code == status.HTTP_403_FORBIDDEN
        assert excinfo.value.detail == "Invalid authentication credentials"

    def test_fail_to_authorize_request_due_to_invalid_scheme_with_auto_error_false(
        self,
        empty_request,
        jwt_token: CognitoAccessToken,
        signing_key,
    ):
        bearer_token = generate_bearer_token(jwt_token, signing_key)
        empty_request.headers = {
            "Authorization": f"Bear {bearer_token}",
        }
        jwt_bearer = JWTBearer(
            Settings(),
            auto_error=False,
        )

        assert jwt_bearer(empty_request) is None

    def test_fail_to_authorize_request_due_to_missing_credentials(
        self, empty_request: Mock
    ):
        jwt_bearer = JWTBearer(Settings())

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert status.HTTP_403_FORBIDDEN == excinfo.value.status_code
        assert excinfo.value.detail == NOT_AUTHENTICATED

    def test_fail_to_authorize_request_due_to_missing_credentials_with_auto_error_false(
        self, empty_request: Mock
    ):
        jwt_bearer = JWTBearer(
            Settings(),
            auto_error=False,
        )

        result = jwt_bearer(empty_request)

        assert result is None

    def test_fail_to_authorize_request_due_to_invalid_authentication_credentials(
        self, jwt_bearer: JWTBearer, jwt_token: CognitoAccessToken, signing_key
    ):
        request = Mock()
        bearer_token = generate_bearer_token(jwt_token, signing_key)
        request.headers = {
            "Authorization": f"Basic {bearer_token}",
        }

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(request)

        assert excinfo.value.status_code == status.HTTP_403_FORBIDDEN
        assert excinfo.value.detail == "Invalid authentication credentials"

    def test_fail_to_authorize_request_with_valid_query_token(
        self,
        empty_request: Mock,
        jwt_bearer: JWTBearer,
        jwt_token: CognitoAccessToken,
        signing_key,
    ):
        empty_request.query_params = {
            "token": generate_bearer_token(jwt_token, signing_key)
        }

        with pytest.raises(HTTPException) as excinfo:
            jwt_bearer(empty_request)

        assert excinfo.value.detail == NOT_AUTHENTICATED
        assert status.HTTP_403_FORBIDDEN == excinfo.value.status_code

    @pytest.mark.parametrize("auto_error", [True, False])
    def test_fail_to_authorize_request_due_to_expired_token(
        self,
        empty_request: Mock,
        settings: Settings,
        signing_key,
        auto_error: bool,
    ):
        now = datetime.now(UTC)
        expired_token = CognitoAccessToken(
            jti="expired-token",
            exp=int((now - timedelta(days=365)).timestamp()),
            iat=int(now.timestamp()),
            iss=Settings().cognito_issuer,
            client_id=Settings().cognito_client_id,
            token_use="access",
            sub="test-user-id",
        )
        bearer_token = generate_bearer_token(expired_token, signing_key)
        empty_request.headers = {"Authorization": f"Bearer {bearer_token}"}

        with pytest.raises(HTTPException) as excinfo:
            JWTBearer(settings, auto_error=auto_error)(empty_request)

        assert excinfo.value.detail == NOT_AUTHENTICATED
        assert status.HTTP_403_FORBIDDEN == excinfo.value.status_code

    def test_successfully_authorize_request(
        self,
        jwt_bearer: JWTBearer,
        jwt_token: CognitoAccessToken,
        valid_request: Request,
    ):
        result = jwt_bearer(valid_request)

        assert jwt_token.model_dump() == result.model_dump()


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://other.example.test"},
        {"client_id": "other"},
        {"token_use": "id"},
        {"iat": 4102444800},
    ],
)
def test_incompatible_claims_return_forbidden(
    jwt_token, signing_key, jwt_bearer, changes
):
    claims = jwt_token.model_dump(by_alias=True, exclude_none=True) | changes
    signed = jwt.encode(
        claims, signing_key, algorithm="RS256", headers={"kid": "fixture"}
    )
    with pytest.raises(HTTPException) as error:
        jwt_bearer(Mock(headers={"Authorization": f"Bearer {signed}"}))
    assert error.value.status_code == 403


@pytest.mark.parametrize("algorithm", ["none", "HS256", "RS256"])
def test_untrusted_signature_is_rejected(jwt_token, signing_key, jwt_bearer, algorithm):
    import secrets

    from cryptography.hazmat.primitives.asymmetric import rsa

    keys = {
        "none": None,
        "HS256": secrets.token_bytes(32),
        "RS256": rsa.generate_private_key(65537, 2048),
    }
    signed = jwt.encode(
        jwt_token.model_dump(by_alias=True, exclude_none=True),
        keys[algorithm],
        algorithm=algorithm,
        headers={"kid": "fixture"},
    )
    with pytest.raises(HTTPException) as error:
        jwt_bearer(Mock(headers={"Authorization": f"Bearer {signed}"}))
    assert error.value.status_code == 403


@pytest.mark.parametrize("failure", ["network", "malformed"])
def test_unavailable_keys_fail_closed(valid_request, jwt_bearer, monkeypatch, failure):
    import io
    from urllib.error import URLError

    def open_jwks(*args, **kwargs):
        if failure == "network":
            raise URLError("unavailable")
        return io.BytesIO(b"invalid JSON")

    fetch = Mock(side_effect=open_jwks)
    monkeypatch.setattr("urllib.request.OpenerDirector.open", fetch)
    for _ in range(2):
        with pytest.raises(HTTPException) as error:
            jwt_bearer(valid_request)
        assert error.value.status_code == 403
    assert fetch.call_count == 1


def test_key_rotation_respects_refresh_cooldown(
    jwt_token, signing_key, jwt_bearer, monkeypatch
):
    import io
    import json
    from unittest.mock import patch

    from cryptography.hazmat.primitives.asymmetric import rsa
    from jwt.algorithms import RSAAlgorithm

    keys = [signing_key, rsa.generate_private_key(65537, 2048)]

    def response(key, kid):
        jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        return io.BytesIO(json.dumps({"keys": [dict(jwk, kid=kid)]}).encode())

    def request(index):
        signed = jwt.encode(
            jwt_token.model_dump(by_alias=True, exclude_none=True),
            keys[index],
            algorithm="RS256",
            headers={"kid": str(index)},
        )
        return Mock(headers={"Authorization": f"Bearer {signed}"})

    with patch(
        "urllib.request.OpenerDirector.open",
        side_effect=[response(key, str(i)) for i, key in enumerate(keys)],
    ) as fetch:
        monkeypatch.setattr("jwt.jwks_client.time.monotonic", lambda: 100)
        assert jwt_bearer(request(0)).sub == jwt_token.sub
        for _ in range(3):
            with pytest.raises(HTTPException):
                jwt_bearer(request(1))
        assert fetch.call_count == 1
        monkeypatch.setattr("jwt.jwks_client.time.monotonic", lambda: 131)
        assert jwt_bearer(request(1)).sub == jwt_token.sub
        assert fetch.call_count == 2


def test_concurrent_requests_keep_distinct_subjects(jwt_token, signing_key, jwt_bearer):
    from concurrent.futures import ThreadPoolExecutor

    def validate(subject):
        claims = jwt_token.model_dump(by_alias=True, exclude_none=True) | {
            "sub": subject
        }
        signed = jwt.encode(
            claims, signing_key, algorithm="RS256", headers={"kid": "fixture"}
        )
        return jwt_bearer(Mock(headers={"Authorization": f"Bearer {signed}"})).sub

    subjects = [str(i) for i in range(24)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(validate, subjects)) == subjects


def test_tampered_signature_is_rejected(valid_request, jwt_bearer):
    header, payload, signature = valid_request.headers["Authorization"].split(".")
    first = "A" if signature[0] != "A" else "B"
    valid_request.headers["Authorization"] = ".".join(
        [header, payload, first + signature[1:]]
    )
    with pytest.raises(HTTPException) as error:
        jwt_bearer(valid_request)
    assert error.value.status_code == 403


@pytest.mark.parametrize(
    "aud", [None, "https://test-personal-backend-service", "https://other.example.test"]
)
def test_audience_is_not_part_of_the_cognito_contract(
    settings, jwt_token, signing_key, aud
):
    # Cognito binds access tokens to the app client (client_id); aud only shows up
    # with a resource binding and must neither be required nor matched.
    claims = jwt_token.model_dump(exclude_none=True)
    if aud is not None:
        claims["aud"] = aud
    signed = jwt.encode(
        claims, signing_key, algorithm="RS256", headers={"kid": "fixture"}
    )
    verified = JWTBearer(settings)(Mock(headers={"Authorization": f"Bearer {signed}"}))
    assert verified is not None
    assert verified.sub == jwt_token.sub


def test_groups_are_read_from_the_cognito_claim(settings, jwt_token, signing_key):
    claims = jwt_token.model_dump() | {"cognito:groups": ["posts-read", "other"]}
    signed = jwt.encode(
        claims, signing_key, algorithm="RS256", headers={"kid": "fixture"}
    )
    verified = JWTBearer(settings)(Mock(headers={"Authorization": f"Bearer {signed}"}))
    assert verified is not None
    assert verified.groups == ["posts-read", "other"]
    assert verified.in_any_group("posts-read")
    assert not verified.in_any_group("posts-write")


def test_legacy_timestamp_and_subject_formats_remain_accepted(
    jwt_token, signing_key, jwt_bearer
):
    claims = jwt_token.model_dump() | {
        "exp": str(jwt_token.exp),
        "iat": str(jwt_token.iat),
        "sub": "",
    }
    signed = jwt.encode(
        claims, signing_key, algorithm="RS256", headers={"kid": "fixture"}
    )
    verified = jwt_bearer(Mock(headers={"Authorization": f"Bearer {signed}"}))
    assert verified is not None
    assert (verified.exp, verified.iat, verified.sub) == (
        jwt_token.exp,
        jwt_token.iat,
        "",
    )


@pytest.mark.parametrize("auto_error", [True, False])
def test_unexpected_jwt_validation_error_fails_closed(
    valid_request, settings, monkeypatch, auto_error
):
    decoder = Mock(side_effect=RuntimeError("fixture failure"))
    monkeypatch.setattr("app.jwt_bearer.jwt.decode", decoder)
    bearer = JWTBearer(settings, auto_error=auto_error)
    if auto_error:
        with pytest.raises(HTTPException) as error:
            bearer(valid_request)
        assert error.value.status_code == status.HTTP_403_FORBIDDEN
        assert error.value.detail == NOT_AUTHENTICATED
    else:
        assert bearer(valid_request) is None
    decoder.assert_called_once()
