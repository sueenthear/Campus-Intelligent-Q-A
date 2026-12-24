from __future__ import annotations


class AppError(Exception):
    status_code: int = 400
    error_code: str = "bad_request"

    def __init__(self, detail: str, *, status_code: int | None = None, error_code: str | None = None):
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code


class NotFoundError(AppError):
    status_code = 404
    error_code = "not_found"


class ConflictError(AppError):
    status_code = 409
    error_code = "conflict"


class ForbiddenError(AppError):
    status_code = 403
    error_code = "forbidden"


class ValidationError(AppError):
    status_code = 422
    error_code = "validation_error"
