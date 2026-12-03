import time
from functools import lru_cache
from typing import Any

import jwt
from aws_lambda_powertools import Logger
from fastapi import HTTPException, Request, status
from fastapi.security.http import (
    HTTPAuthorizationCredentials,
)
from fastapi.security.utils import get_authorization_scheme_param
from jwt import ExpiredSignatureError, PyJWKClient, PyJWKClientError

from app.models.auth import CognitoAccessToken
from app.settings import Settings

logger = Logger(utc=True)

ERROR_MESSAGE_NOT_AUTHENTICATED = "Not authenticated"


class HTTPBearer:
    def __init__(self, auto_error: bool = True):
        self._auto_error = auto_error

    def __call__(self, request: Request) -> HTTPAuthorizationCredentials | None:
        authorization = request.headers.get("Authorization")
        if authorization is not None:
            return self._get_authorization_credentials_from_header(authorization)
        if self._auto_error:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=ERROR_MESSAGE_NOT_AUTHENTICATED,
            )
        return None

    def _get_authorization_credentials_from_header(
        self, authorization: str
    ) -> HTTPAuthorizationCredentials | None:
        scheme, credentials = get_authorization_scheme_param(authorization)
        if not (authorization and scheme and credentials):
            logger.warning("Missing authorization scheme or credentials")
            if self._auto_error:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=ERROR_MESSAGE_NOT_AUTHENTICATED,
                )
            else:
                return None
        if scheme.lower() != "bearer":
            logger.warning("Invalid authentication scheme")
            if self._auto_error:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Invalid authentication credentials",
                )
            else:
                return None
        return HTTPAuthorizationCredentials(scheme=scheme, credentials=credentials)


class _BoundedJWKClient(PyJWKClient):
    _retry_after: float = 0

    def fetch_data(self) -> Any:
        # PyJWKClient serializes key resolution but only cools down successful fetches.
        now = time.monotonic()
        if now < self._retry_after:
            raise PyJWKClientError("JWKS refresh is cooling down")
        self._retry_after = now + self.cooldown_duration
        return super().fetch_data()


@lru_cache(maxsize=4)
def get_jwks_client(url: str) -> PyJWKClient:
    return _BoundedJWKClient(url, timeout=3, lifespan=300, cooldown_duration=30)


class JWTBearer:
    def __init__(self, settings: Settings, auto_error: bool = True):
        self._settings = settings
        self._auto_error = auto_error

    def __call__(self, request: Request) -> CognitoAccessToken | None:
        credentials = HTTPBearer(self._auto_error)(request)
        if credentials is None:
            return None
        try:
            token = credentials.credentials
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
                raise ValueError("Invalid signing header")
            key = get_jwks_client(self._settings.cognito_jwks_url).get_signing_key(kid)
            # Cognito ties access tokens to an app client via client_id (checked
            # below); aud only appears with a resource binding, so it is ignored.
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self._settings.cognito_issuer,
                options={
                    "verify_aud": False,
                    "require": [
                        "iss",
                        "exp",
                        "iat",
                        "sub",
                        "jti",
                        "client_id",
                        "token_use",
                    ],
                },
            )
            payload = CognitoAccessToken.model_validate(claims)
            if payload.client_id != self._settings.cognito_client_id:
                raise ValueError("Invalid client")
            return payload
        except Exception as error:
            logger.warning(
                "Invalid authentication token", extra={"reason": type(error).__name__}
            )
            if self._auto_error or isinstance(error, ExpiredSignatureError):
                raise HTTPException(
                    status_code=403, detail=ERROR_MESSAGE_NOT_AUTHENTICATED
                ) from None
            return None
