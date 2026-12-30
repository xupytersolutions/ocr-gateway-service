import shutil
import time
from pathlib import Path
from uuid import UUID

from app.config import settings
from app.modules.ocr.errors import InvalidDocumentError


def _root() -> Path:
    return Path(settings.ocr_temp_dir)


def save_document(request_id: UUID, data: bytes, extension: str) -> str:
    directory = _root() / str(request_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"source{extension}"
    path.write_bytes(data)
    return str(path)


def load_document(path: str) -> bytes:
    candidate = Path(path)
    try:
        return candidate.read_bytes()
    except OSError as exc:
        raise InvalidDocumentError("Stored document could not be read") from exc


def delete_request_files(request_id: UUID) -> None:
    directory = _root() / str(request_id)
    if directory.exists():
        shutil.rmtree(directory, ignore_errors=True)


def sweep_expired(ttl_seconds: int) -> int:
    root = _root()
    if not root.exists():
        return 0
    cutoff = time.time() - ttl_seconds
    removed = 0
    for child in root.iterdir():
        if child.is_dir() and child.stat().st_mtime < cutoff:
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
    return removed
