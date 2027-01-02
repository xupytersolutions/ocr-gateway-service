# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false
from __future__ import annotations

import asyncio
import threading

from fastapi.testclient import TestClient


class ProcessorThread:
    def __init__(self, client: TestClient) -> None:
        self._factory = client.session_factory
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        asyncio.run(self._loop())

    async def _loop(self) -> None:
        from app.worker.processor import process_next_job

        while not self._stop.is_set():
            did = await process_next_job(self._factory, "test-worker")
            if not did:
                await asyncio.sleep(0.05)

    def __enter__(self) -> ProcessorThread:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


def run_processor_once(client: TestClient) -> None:
    from app.worker.processor import process_next_job

    factory = client.session_factory
    asyncio.run(process_next_job(factory, "test-worker"))
