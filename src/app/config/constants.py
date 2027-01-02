REQUEST_ID_HEADER = "X-Request-ID"
CORRELATION_ID_HEADER = "X-Correlation-ID"
MAX_TRACE_ID_LENGTH = 64

MAX_METHOD_LENGTH = 16
MAX_PATH_LENGTH = 512
MAX_REQUEST_ID_LENGTH = 128

SERVER_ERROR_STATUS = 500
RATE_LIMIT_STATUS = 429
P95 = 0.95

OUTCOME_RETRIED = "retried"
OUTCOME_FAILED = "failed"
OUTCOME_COMPLETED = "completed"
OUTCOME_LOST = "lost"

OCR_FORMATS = ("pdf", "png", "jpeg", "bmp", "tiff")
AUTO_LANGUAGE = "auto"
AUTO_FALLBACK_CANDIDATES = [
    "arabic",
    "ch",
    "en",
    "cyrillic",
    "devanagari",
    "japan",
    "korean",
    "latin",
]

EVENT_REQUEST_COMPLETED = "ocr.request.completed"
EVENT_REQUEST_FAILED = "ocr.request.failed"
WEBHOOK_PROCESSING = "processing"

DOCLAYOUT_TABLE_LABEL = "table"
DOCLAYOUT_SCORE_THRESHOLD = 0.5
DOCLAYOUT_INPUT_SIZE = 1024

SERVICE_NAME = "ocr-gateway-service"
DEFAULT_WINDOW_HOURS = 24
