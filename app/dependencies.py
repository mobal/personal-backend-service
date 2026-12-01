from functools import lru_cache
from typing import Annotated, Any

import boto3
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer
from fastapi.security.http import HTTPAuthorizationCredentials

from app.jwt_bearer import JWTBearer
from app.models.auth import CognitoAccessToken
from app.repositories.post_repository import PostRepository
from app.services.attachment_service import AttachmentService
from app.services.post_service import PostService
from app.services.publisher_service import PublisherService
from app.services.rss_service import RSSService
from app.services.s3_storage_service import S3StorageService
from app.services.sshfs_storage_service import SSHFSStorageService
from app.settings import Settings


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_db_client() -> Any:
    return boto3.resource("dynamodb")


def get_s3_client() -> Any:
    return boto3.client("s3")


def get_post_repository(
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Any, Depends(get_db_client)],
) -> PostRepository:
    return PostRepository(
        table_name=f"{settings.stage}-{settings.app_name}-posts",
        db=db,
    )


def get_s3_storage_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> S3StorageService:
    return S3StorageService(
        region=settings.aws_region,
    )


def get_post_service(
    post_repository: Annotated[PostRepository, Depends(get_post_repository)],
) -> PostService:
    return PostService(post_repository=post_repository)


def get_rss_service(
    post_service: Annotated[PostService, Depends(get_post_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RSSService:
    return RSSService(post_service=post_service, settings=settings)


def get_sshfs_storage_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> SSHFSStorageService:
    return SSHFSStorageService(known_hosts=settings.ssh_known_hosts)


def get_attachment_service(
    post_service: Annotated[PostService, Depends(get_post_service)],
    s3_service: Annotated[S3StorageService, Depends(get_s3_storage_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AttachmentService:
    return AttachmentService(
        settings=settings,
        post_service=post_service,
        storage_service=s3_service,
    )


def get_publisher_service(
    post_service: Annotated[PostService, Depends(get_post_service)],
    sshfs_service: Annotated[SSHFSStorageService, Depends(get_sshfs_storage_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PublisherService:
    return PublisherService(
        post_service=post_service,
        storage_service=sshfs_service,
        settings=settings,
    )


# auto_error=False: this scheme only advertises the security requirement in
# OpenAPI; JWTBearer below does the actual parsing/validation and raises 403.
_bearer_security = HTTPBearer(
    auto_error=False,
    bearerFormat="JWT",
    description=(
        "Cognito access token (RS256) for this service, sent as `Authorization: Bearer <token>`."
    ),
)


def get_jwt_bearer(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    _security: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_security)
    ] = None,
) -> CognitoAccessToken:
    """FastAPI dependency that validates JWT and returns the decoded token."""
    bearer = JWTBearer(settings)
    token = bearer(request)
    # JWTBearer with auto_error=True (default) always returns CognitoAccessToken or raises
    assert token is not None
    return token


def get_optional_jwt_bearer(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    _security: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_security)
    ] = None,
) -> CognitoAccessToken | None:
    """Return the decoded token, or None when the request carries no credentials.

    Public reads use this to serve more to the author. Credentials that are
    present must be valid: a bad or expired token is rejected with 403 rather
    than silently treated as an anonymous reader.
    """
    if request.headers.get("Authorization") is None:
        return None
    return get_jwt_bearer(request, settings, _security)


def _has_admin_access(token: CognitoAccessToken, settings: Settings) -> bool:
    scope = settings.cognito_required_scope
    return settings.cognito_admin_group in token.groups and (
        scope is None or scope in token.scope.split()
    )


def require_blog_admin(
    token: Annotated[CognitoAccessToken, Depends(get_jwt_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CognitoAccessToken:
    if not _has_admin_access(token, settings):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return token


def can_read_unpublished(
    token: Annotated[CognitoAccessToken | None, Depends(get_optional_jwt_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> bool:
    return token is not None and _has_admin_access(token, settings)
