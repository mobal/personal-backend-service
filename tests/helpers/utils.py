import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.settings import Settings


def generate_jwt_token(
    signing_key,
    user_dict: dict[str, str | None],
    exp: int = 1,
    *,
    groups: tuple[str, ...] = ("posts-write",),
    claims: dict | None = None,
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
                "jti": token_id,
                "sub": user_dict["id"],
                "cognito:groups": list(groups),
            }
            | (claims or {}),
            signing_key,
            algorithm="RS256",
            headers={"kid": "fixture"},
        ),
        token_id,
    )
