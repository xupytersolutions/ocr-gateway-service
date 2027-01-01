from __future__ import annotations

import os

from app.config import settings


def apply_worker_environment() -> None:
    os.environ.setdefault("MALLOC_ARENA_MAX", str(settings.malloc_arena_max))
    os.environ.setdefault("OMP_NUM_THREADS", str(settings.ort_intra_op_threads))
    os.environ.setdefault("ORT_INTRA_OP_THREADS", str(settings.ort_intra_op_threads))
    os.environ.setdefault("ORT_INTER_OP_THREADS", str(settings.ort_inter_op_threads))
