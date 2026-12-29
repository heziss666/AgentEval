"""Offline per-attempt metering. No requests, response bodies or credentials in exports."""

from collections import Counter
from decimal import Decimal
import json
from . import judge_archive


def token_fields(raw):
    """Retain unknown counters as None. Cache counters are subsets of the input."""
    data = raw if isinstance(raw, dict) else {}
    details = data.get("prompt_tokens_details")
    d = details if isinstance(details, dict) else {}

    def number(*items):
        return next((x for x in items if type(x) is int and x >= 0), None)

    prompt = number(data.get("prompt_tokens"))
    output = number(data.get("completion_tokens"))
    hit = number(
        data.get("cached_input_tokens"),
        data.get("prompt_cache_hit_tokens"),
        data.get("cached_tokens"),
        d.get("cached_tokens"),
    )
    write = number(
        data.get("cache_creation_input_tokens"),
        data.get("cache_write_tokens"),
        d.get("cache_write_tokens"),
        d.get("cache_creation_tokens"),
    )
    if prompt is None or (hit or 0) + (write or 0) > prompt:
        hit = write = None
    return dict(prompt=prompt, completion=output, cache_read=hit, cache_write=write)


def attempts(row, key, docs, config, seen):
    """Archive attempt indices include network failures with no response body."""
    calls = row.get("attempts", [])
    archived = {}
    for rid in row.get("response_ids", []):
        if rid in seen:
            raise ValueError("同一份响应不能重复入账")
        meta, body = judge_archive.read(rid, key, docs)
        if (
            meta["model"] != config["model"]
            or meta["provider"] != config["provider"]
            or meta.get("protocol") != config.get("triple_protocol")
        ):
            raise ValueError("响应与模型或协议不匹配")
        index = meta["attempt"]
        if type(index) is not int or not 1 <= index <= len(calls) or index in archived:
            raise ValueError("响应次序与调用记录不一致")
        seen.add(rid)
        try:
            obj = json.loads(body)
            u = obj.get("usage") if isinstance(obj, dict) else None
        except (ValueError, RecursionError):
            u = None
        archived[index] = (rid, u)
    for index, status in enumerate(calls, 1):
        rid, src = archived.get(index, (None, None))
        stored = row.get("usage") if index == len(calls) and status == "ok" else None
        fields = token_fields(src)
        old = token_fields(stored)
        for k, x in old.items():
            if x is None:
                continue
            if fields[k] is not None and fields[k] != x:
                raise ValueError("响应与本地记录的用量不一致")
            fields[k] = x
        known = fields["prompt"] is not None and fields["completion"] is not None
        yield dict(
            attempt=index,
            status=status,
            response_id=rid,
            known=known,
            source="archive" if src else "verdict" if stored else "unknown",
            **fields,
        )


def ledger(record, docs, seen):
    config = record["config"]
    for key, row in record["rows"].items():
        events = record.get("history", {}).get(key, []) + [row]
        for n, event in enumerate(events, 1):
            for part in attempts(event, key, docs, config, seen):
                yield dict(criterion=key, round=n, **part)


def summarize(entries, prices):
    """Fixed historical scenario, ignoring cache discounts. Never impute missing fees."""
    count = Counter()
    fee = Decimal("0")
    for item in entries:
        count["calls"] += 1
        count["retried"] += int(item.get("round", 1) > 1 or item["attempt"] > 1)
        count["unknown"] += int(not item["known"])
        count["error_with_usage"] += int(item["known"] and item["status"] != "ok")
        for k in ("prompt", "completion", "cache_read", "cache_write"):
            if item[k] is not None:
                count[k] += item[k]
                count[k + "_provided"] += 1
        if item["known"]:
            fee += (
                Decimal(str(prices[0])) * item["prompt"]
                + Decimal(str(prices[1])) * item["completion"]
            )
    result = {k: count[k] for k in ("calls", "retried", "unknown", "error_with_usage")}
    for k in ("prompt", "completion", "cache_read", "cache_write"):
        result[k] = count[k] if count[k + "_provided"] else None
        result[k + "_provided"] = count[k + "_provided"]
    result["estimated_cny"] = (
        float(fee / 1000000) if count["calls"] > count["unknown"] else None
    )
    return result
