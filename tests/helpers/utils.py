import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.settings import Settings


def generate_jwt_token(
    signing_key,
    user_dict: dict[str, str | None],
    exp: int = 1,
    *,
    audience: str | None = None,
    scopes: tuple[str, ...] = ("posts:write",),
) -> tuple[str, str]:
    settings = Settings()
    iat = datetime.now(UTC)
    exp = iat + timedelta(hours=exp)
    token_id = str(uuid.uuid4())
    return (
        jwt.encode(
            {
                "exp": int(exp.timestamp()),
                "iat": int(iat.timestamp()),
                "iss": settings.cognito_issuer,
                "token_use": "access",
                "client_id": settings.cognito_client_id,
                "aud": audience or settings.jwt_audience,
                "jti": token_id,
                "sub": user_dict["id"],
                "scope": " ".join(
                    f"{settings.cognito_audience}/{name}" for name in scopes
                ),
            },
            signing_key,
            algorithm="RS256",
            headers={"kid": "fixture"},
        ),
        token_id,
    )
