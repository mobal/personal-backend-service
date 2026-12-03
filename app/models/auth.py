from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

POSTS_READ_GROUP = "posts-read"
POSTS_WRITE_GROUP = "posts-write"


class CognitoAccessToken(BaseModel):
    """Claims of a Cognito user pool access token.

    Cognito binds an access token to its app client through `client_id` and only
    adds `aud` when the client requests a resource binding, so `aud` is not part
    of this contract. Group membership arrives in `cognito:groups`.
    """

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    sub: str
    iss: str
    exp: int
    iat: int
    client_id: str
    token_use: Literal["access"]
    jti: str
    groups: list[str] = Field(default_factory=list, alias="cognito:groups")

    def in_any_group(self, *names: str) -> bool:
        return any(name in self.groups for name in names)
