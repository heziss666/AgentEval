"""Local, per-attempt Judge HTTP bodies. Never copy request headers into results."""

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import uuid


def root():
    from .store import home

    return home() / "judge-responses"


def documents_digest(docs):
    # File order is significant: 0:4 addresses a particular file.
    return hashlib.sha256(
        json.dumps(list(docs.items()), ensure_ascii=False).encode()
    ).hexdigest()


def capture(response, cfg, item_id, docs, attempt, *, secret):
    """Persist before status, JSON, schema or evidence checks. Fail closed on I/O."""
    dest = root()
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    ident = uuid.uuid4().hex
    body = response.content
    redacted = bool(secret and secret.encode() in body)
    if redacted:
        body = body.replace(secret.encode(), b"[redacted]")
    try:
        content = {"body": body.decode("utf-8")}
    except UnicodeDecodeError:
        content = {"body_base64": base64.b64encode(body).decode("ascii")}
    try:
        request_hash = hashlib.sha256(response.request.content).hexdigest()
    except RuntimeError:
        request_hash = None
    record = dict(
        version=1,
        created=datetime.now(timezone.utc).isoformat(),
        model=cfg["model"],
        provider=cfg.get("provider"),
        protocol=cfg.get("triple_protocol"),
        prompt_version=cfg.get("version"),
        criterion_id=item_id,
        documents_sha256=documents_digest(docs),
        request_sha256=request_hash,
        attempt=attempt,
        status=response.status_code,
        redacted=redacted,
        body_sha256=hashlib.sha256(body).hexdigest(),
        **content,
    )
    tmp = dest / (ident + ".tmp")
    with open(tmp, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as fh:
        fh.write(json.dumps(record, ensure_ascii=False).encode("utf-8"))
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(dest / (ident + ".json"))
    return ident


def read(ident, item_id, docs):
    if not re.fullmatch("[0-9a-f]{32}", ident):
        raise ValueError("无效的响应编号")
    record = json.loads((root() / (ident + ".json")).read_text("utf-8"))
    if (
        record["version"] != 1
        or record["criterion_id"] != item_id
        or record["documents_sha256"] != documents_digest(docs)
    ):
        raise ValueError("引用的评分项或交付材料不匹配")
    body = (
        record["body"].encode("utf-8")
        if "body" in record
        else base64.b64decode(record["body_base64"], validate=True)
    )
    if hashlib.sha256(body).hexdigest() != record["body_sha256"]:
        raise ValueError("归档响应校验失败")
    return record, body
