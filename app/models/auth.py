from typing import Literal

from pydantic import BaseModel


class CognitoAccessToken(BaseModel):
    sub: str
    iss: str
    exp: int
    iat: int
    client_id: str
    token_use: Literal["access"]
    aud: str | None = None
    jti: str
    scope: str = ""
