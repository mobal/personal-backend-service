from typing import Annotated

from aws_lambda_powertools import Logger
from fastapi import APIRouter, Depends, Path, Response, status
from fastapi.responses import RedirectResponse

from app.dependencies import (
    can_read_unpublished,
    get_attachment_service,
    require_blog_admin,
)
from app.models.auth import CognitoAccessToken
from app.models.response import (
    Attachment as AttachmentResponse,
    ErrorResponse,
    ValidationErrorResponse,
)
from app.schemas.attachment_schema import MAX_ATTACHMENT_SIZE_MB, CreateAttachment
from app.services.attachment_service import AttachmentService

logger = Logger()

router = APIRouter()

ERROR_RESPONSE_MISSING_OR_INVALID_JWT = {
    403: {"model": ErrorResponse, "description": "Missing or invalid JWT"}
}
ERROR_RESPONSE_POST_NOT_FOUND = {
    404: {"model": ErrorResponse, "description": "Post not found"}
}
ERROR_RESPONSE_ATTACHMENT_NOT_FOUND = {
    404: {"model": ErrorResponse, "description": "Attachment not found"}
}
ERROR_RESPONSE_VALIDATION_FAILED = {
    422: {
        "model": ValidationErrorResponse,
        "description": "Request body failed validation",
    }
}

OPTIONAL_JWT = (
    "Reads are public for published posts; with a blog administrator access token they also work for "
    "drafts and scheduled posts. Credentials that are sent must be valid, "
    "otherwise the request fails with 403."
)

POST_UUID = Path(
    description="UUID of the post the attachment belongs to",
    examples=["84898870-a3f6-45b7-b2af-542728b2d290"],
)
ATTACHMENT_UUID = Path(
    description="UUID of the attachment",
    examples=["00fc23e8-e3a9-48e2-869a-ae2ec4abd36e"],
)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        **ERROR_RESPONSE_MISSING_OR_INVALID_JWT,
        **ERROR_RESPONSE_POST_NOT_FOUND,
        **ERROR_RESPONSE_VALIDATION_FAILED,
    },
    summary="Add an attachment to a post",
    description=(
        f"Uploads a file (base64-encoded, up to {MAX_ATTACHMENT_SIZE_MB} MB) to S3 "
        "and links it to "
        "the post. The MIME type is guessed from the file extension. Requires "
        "a blog administrator access token. On success the response body is empty and the new "
        "attachment is addressed in the `Location` header."
    ),
    response_description="Created — the response body is empty; the new "
    "attachment is addressed in the Location header",
)
def add_attachment(
    create_attachment: CreateAttachment,
    post_uuid: Annotated[str, POST_UUID],
    attachment_service: Annotated[AttachmentService, Depends(get_attachment_service)],
    token: Annotated[CognitoAccessToken, Depends(require_blog_admin)],
):
    attachment = attachment_service.add_attachment(
        post_uuid,
        create_attachment.name,
        create_attachment.data,
        (
            create_attachment.display_name
            if create_attachment.display_name
            else create_attachment.name
        ),
    )
    return Response(
        status_code=status.HTTP_201_CREATED,
        headers={"Location": f"/api/v1/posts/{post_uuid}/attachments/{attachment.id}"},
    )


@router.get(
    "/{attachment_uuid}",
    status_code=status.HTTP_200_OK,
    responses={
        **ERROR_RESPONSE_MISSING_OR_INVALID_JWT,
        **ERROR_RESPONSE_POST_NOT_FOUND,
        **ERROR_RESPONSE_ATTACHMENT_NOT_FOUND,
        **ERROR_RESPONSE_VALIDATION_FAILED,
    },
    summary="Get an attachment by UUID",
    description=(
        "Returns attachment metadata with a stable, API-relative download URL. "
        "The download endpoint redirects to a short-lived S3 URL. " + OPTIONAL_JWT
    ),
)
def get_attachment_by_uuid(
    post_uuid: Annotated[str, POST_UUID],
    attachment_uuid: Annotated[str, ATTACHMENT_UUID],
    attachment_service: Annotated[AttachmentService, Depends(get_attachment_service)],
    include_unpublished: Annotated[bool, Depends(can_read_unpublished)],
) -> AttachmentResponse:
    return attachment_service.get_attachment_by_id(
        post_uuid, attachment_uuid, include_unpublished=include_unpublished
    )


@router.get(
    "/{attachment_uuid}/download",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses={
        **ERROR_RESPONSE_MISSING_OR_INVALID_JWT,
        **ERROR_RESPONSE_POST_NOT_FOUND,
        **ERROR_RESPONSE_ATTACHMENT_NOT_FOUND,
    },
    summary="Download an attachment",
    description=(
        "Redirects to a fresh signed S3 URL. The redirect is not cached; "
        "the stable API URL can be reused. " + OPTIONAL_JWT
    ),
)
def download_attachment(
    post_uuid: Annotated[str, POST_UUID],
    attachment_uuid: Annotated[str, ATTACHMENT_UUID],
    attachment_service: Annotated[AttachmentService, Depends(get_attachment_service)],
    include_unpublished: Annotated[bool, Depends(can_read_unpublished)],
) -> RedirectResponse:
    return RedirectResponse(
        url=attachment_service.get_attachment_download_url(
            post_uuid, attachment_uuid, include_unpublished=include_unpublished
        ),
        status_code=status.HTTP_302_FOUND,
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    responses={
        **ERROR_RESPONSE_MISSING_OR_INVALID_JWT,
        **ERROR_RESPONSE_POST_NOT_FOUND,
        **ERROR_RESPONSE_VALIDATION_FAILED,
    },
    summary="List attachments of a post",
    description=(
        "Returns the metadata (including stable, API-relative download URLs) "
        "of every attachment linked to the post. " + OPTIONAL_JWT
    ),
)
def get_attachments(
    post_uuid: Annotated[str, POST_UUID],
    attachment_service: Annotated[AttachmentService, Depends(get_attachment_service)],
    include_unpublished: Annotated[bool, Depends(can_read_unpublished)],
) -> list[AttachmentResponse]:
    return attachment_service.get_attachments(
        post_uuid, include_unpublished=include_unpublished
    )
