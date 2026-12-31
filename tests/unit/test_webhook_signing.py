from app.modules.webhooks.signing import serialize_payload, sign_payload, verify_signature

SECRET = "unit-test-secret"
BODY = serialize_payload({"id": "evt_1", "event": "ocr.request.completed", "data": {"a": 1}})


def test_signature_roundtrip() -> None:
    timestamp = "1767225600"
    signature = sign_payload(SECRET, timestamp, BODY)
    assert signature.startswith("v1=")
    assert verify_signature(
        secret=SECRET,
        timestamp=timestamp,
        signature=signature,
        body=BODY,
        tolerance_seconds=300,
        now=1767225700,
    )


def test_signature_rejects_tampered_body() -> None:
    timestamp = "1767225600"
    signature = sign_payload(SECRET, timestamp, BODY)
    tampered = BODY.replace(b'"a":1', b'"a":2')
    assert not verify_signature(
        secret=SECRET,
        timestamp=timestamp,
        signature=signature,
        body=tampered,
        tolerance_seconds=300,
        now=1767225600,
    )


def test_signature_rejects_old_timestamp() -> None:
    timestamp = "1767225600"
    signature = sign_payload(SECRET, timestamp, BODY)
    assert not verify_signature(
        secret=SECRET,
        timestamp=timestamp,
        signature=signature,
        body=BODY,
        tolerance_seconds=300,
        now=1767229999,
    )


def test_signature_rejects_wrong_secret() -> None:
    timestamp = "1767225600"
    signature = sign_payload(SECRET, timestamp, BODY)
    assert not verify_signature(
        secret="other-secret",
        timestamp=timestamp,
        signature=signature,
        body=BODY,
        tolerance_seconds=300,
        now=1767225600,
    )
