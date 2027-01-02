from app.core.errors import AppError
from app.modules.ocr.errors_runtime import (
    OcrTimeoutError,
    ProviderExecutionError,
    ProviderUnavailableError,
    TableUnavailableError,
    UnknownProviderError,
    UnsupportedLanguageError,
    UrlFetchError,
)


class OcrBadRequestError(AppError):
    def __init__(self, message: str, code: str = "BAD_REQUEST") -> None:
        super().__init__(code=code, message=message, status_code=400)


class UnsupportedFormatError(AppError):
    def __init__(self, message: str = "Unsupported document format") -> None:
        super().__init__(code="UNSUPPORTED_FORMAT", message=message, status_code=400)


class DocumentTooLargeError(AppError):
    def __init__(self, message: str = "Document exceeds size limit") -> None:
        super().__init__(code="DOCUMENT_TOO_LARGE", message=message, status_code=413)


class TooManyPagesError(AppError):
    def __init__(self, message: str = "Document exceeds page limit") -> None:
        super().__init__(code="TOO_MANY_PAGES", message=message, status_code=400)


class InvalidDocumentError(AppError):
    def __init__(self, message: str = "Document could not be read") -> None:
        super().__init__(code="INVALID_DOCUMENT", message=message, status_code=400)


__all__ = [
    "DocumentTooLargeError",
    "InvalidDocumentError",
    "OcrBadRequestError",
    "OcrTimeoutError",
    "ProviderExecutionError",
    "ProviderUnavailableError",
    "TableUnavailableError",
    "TooManyPagesError",
    "UnknownProviderError",
    "UnsupportedFormatError",
    "UnsupportedLanguageError",
    "UrlFetchError",
]
