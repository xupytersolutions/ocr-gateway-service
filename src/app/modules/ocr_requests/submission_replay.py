from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import ApiPrincipal
from app.core.errors import ConflictError
from app.modules.ocr_requests import dedupe, repository
from app.modules.ocr_requests.presenter import RequestResult, request_out
from app.modules.ocr_requests.waiter import TERMINAL_STATUSES, wait_for_completion


async def find_replay(
    session: AsyncSession,
    principal: ApiPrincipal,
    *,
    idempotency_key: str | None,
    content_hash: str,
    signature: dict[str, object],
    webhook_url: str | None,
    mode: Literal["sync", "async"],
    response_format: str,
) -> RequestResult | None:
    if idempotency_key:
        return await _replay_idempotent(
            session,
            principal,
            idempotency_key=idempotency_key,
            content_hash=content_hash,
            mode=mode,
            response_format=response_format,
        )
    return await _replay_content_duplicate(
        session,
        principal,
        content_hash=content_hash,
        signature=signature,
        webhook_url=webhook_url,
        mode=mode,
        response_format=response_format,
    )


async def _replay_idempotent(
    session: AsyncSession,
    principal: ApiPrincipal,
    *,
    idempotency_key: str,
    content_hash: str,
    mode: Literal["sync", "async"],
    response_format: str,
) -> RequestResult | None:
    existing = await repository.get_by_idempotency(
        session, principal.application.id, idempotency_key
    )
    if existing is None:
        return None
    if existing.content_hash and existing.content_hash != content_hash:
        raise ConflictError(
            "IDEMPOTENCY_CONFLICT",
            "Idempotency key was already used with different content",
        )
    if mode == "sync" and existing.status not in TERMINAL_STATUSES:
        return await wait_for_completion(
            session,
            existing,
            has_webhook=bool(existing.webhook_url),
            idempotent=True,
            response_format=response_format,
        )
    if mode == "sync" and existing.status == "failed":
        return await wait_for_completion(
            session,
            existing,
            has_webhook=False,
            idempotent=True,
            response_format=response_format,
        )
    return RequestResult(
        data=request_out(existing, response_format=response_format),
        idempotent=True,
    )


async def _replay_content_duplicate(
    session: AsyncSession,
    principal: ApiPrincipal,
    *,
    content_hash: str,
    signature: dict[str, object],
    webhook_url: str | None,
    mode: Literal["sync", "async"],
    response_format: str,
) -> RequestResult | None:
    duplicate = await dedupe.find_content_duplicate(
        session,
        principal.application.id,
        content_hash,
        signature,
        webhook_url=webhook_url,
    )
    if duplicate is None:
        return None
    if mode == "sync" and duplicate.status not in TERMINAL_STATUSES:
        return await wait_for_completion(
            session,
            duplicate,
            has_webhook=bool(duplicate.webhook_url),
            idempotent=True,
            deduped_by="content_hash",
            response_format=response_format,
        )
    return RequestResult(
        data=request_out(duplicate, response_format=response_format),
        idempotent=True,
        deduped_by="content_hash",
    )
