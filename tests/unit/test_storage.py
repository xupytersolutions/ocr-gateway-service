# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import time
from pathlib import Path
from uuid import uuid4

import pytest

from app.config import settings
from app.modules.ocr import storage


def test_save_load_delete(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(settings, "ocr_temp_dir", str(tmp_path / "temp"))
    request_id = uuid4()
    path = storage.save_document(request_id, b"%PDF-data", ".pdf")
    assert storage.load_document(path) == b"%PDF-data"
    storage.delete_request_files(request_id)
    assert not Path(path).exists()


def test_sweep_expired(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "temp"
    monkeypatch.setattr(settings, "ocr_temp_dir", str(root))
    old_id, fresh_id = uuid4(), uuid4()
    storage.save_document(old_id, b"old", ".png")
    storage.save_document(fresh_id, b"new", ".png")
    old_dir = root / str(old_id)
    past = time.time() - 7200
    for item in old_dir.iterdir():
        import os

        os.utime(item, (past, past))
    import os

    os.utime(old_dir, (past, past))
    assert storage.sweep_expired(3600) == 1
    assert not old_dir.exists()
    assert (root / str(fresh_id)).exists()
