from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class JWTToken(BaseModel):
    exp: int
    iat: int
    aud: str | None = None
    iss: str | None = None
    jti: str
    sub: Any
    user: dict[str, str | None] | None = None


class CognitoAccessToken(BaseModel):
    model_config = ConfigDict(strict=True)

    sub: str = Field(min_length=1)
    iss: str
    exp: int
    iat: int
    client_id: str
    token_use: Literal["access"]
    scope: str = ""
    groups: list[str] = Field(default_factory=list, alias="cognito:groups")
    aud: str | None = None
    jti: str | None = None
