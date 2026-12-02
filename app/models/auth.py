from typing import Any, Literal

from pydantic import BaseModel


class JWTToken(BaseModel):
    exp: int
    iat: int
    aud: str | None = None
    iss: str | None = None
    jti: str
    sub: Any
    user: dict[str, str | None] | None = None


class CognitoAccessToken(BaseModel):
    sub: str
    iss: str
    exp: int
    iat: int
    client_id: str
    token_use: Literal["access"]
    aud: str | None = None
    jti: str
