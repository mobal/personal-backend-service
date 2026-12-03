from typing import Any

from fastapi import HTTPException, status


class AttachmentNotFoundException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_404_NOT_FOUND, detail=detail)


class BucketNotFoundException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_500_INTERNAL_SERVER_ERROR, detail)


class InvalidPageCursorException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


class InvalidPostTitleException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


class ObjectNotFoundException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_500_INTERNAL_SERVER_ERROR, detail)


class PostAlreadyExistsException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_409_CONFLICT, detail)


class PostNotFoundException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_404_NOT_FOUND, detail=detail)


class PostNotPublishableException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_409_CONFLICT, detail=detail)


class PublishException(HTTPException):
    def __init__(self, detail: Any = None) -> None:
        super().__init__(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=detail)


class PublishingNotConfigured(HTTPException):
    def __init__(self) -> None:
        super().__init__(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Publishing is not configured. Set SSH_HOST, SSH_USERNAME and SSH_ROOT_PATH.",
        )
