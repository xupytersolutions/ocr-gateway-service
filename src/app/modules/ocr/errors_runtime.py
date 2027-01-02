from app.core.errors import AppError


class ProviderUnavailableError(AppError):
    def __init__(self, message: str = "OCR provider unavailable") -> None:
        super().__init__(code="PROVIDER_UNAVAILABLE", message=message, status_code=503)


class ProviderExecutionError(AppError):
    def __init__(self, message: str = "OCR provider failed") -> None:
        super().__init__(code="PROVIDER_ERROR", message=message, status_code=502)


class OcrTimeoutError(AppError):
    def __init__(self, message: str = "OCR processing timed out") -> None:
        super().__init__(code="OCR_TIMEOUT", message=message, status_code=504)


class UrlFetchError(AppError):
    def __init__(self, message: str = "Document URL could not be fetched") -> None:
        super().__init__(code="URL_FETCH_FAILED", message=message, status_code=502)


class TableUnavailableError(AppError):
    def __init__(self, message: str = "Table structure provider unavailable") -> None:
        super().__init__(code="TABLE_UNAVAILABLE", message=message, status_code=503)


class UnknownProviderError(AppError):
    def __init__(self, message: str = "Unknown OCR provider") -> None:
        super().__init__(code="UNKNOWN_PROVIDER", message=message, status_code=500)


class UnsupportedLanguageError(AppError):
    def __init__(self, language: str) -> None:
        super().__init__(
            code="UNSUPPORTED_LANGUAGE",
            message=f"Unsupported language_hint: {language}",
            status_code=400,
        )
