"""Shared JSON and line-reference protocol for API judges."""

import json
import re
import httpx
from . import cli_judge, judge_archive
from .scoring import result

TRIPLE_PROTOCOL = "files-first-v2"


def ask(
    cfg,
    task,
    group,
    item,
    docs,
    unique,
    client,
    halt,
    *,
    token,
    params,
    label,
    prefix,
    archive=True,
):
    experiment = cfg.get("triple_protocol") == TRIPLE_PROTOCOL
    payload = cli_judge.line_payload(
        task, group, item, docs, indexed=True, files_first=experiment
    )
    refs = (
        "Check every required record before deciding. Cite only representative "
        "lines, preferably 1-3 and at most 8 unique refs. For a set, state the "
        "verified count or a specific counterexample in the reason. Do not list "
        "every row. Read the target criterion following the submissions."
        if experiment
        else "Use at most 8 unique refs."
    )
    system = (
        cli_judge.INSTRUCTIONS.replace("prefixed L|", "prefixed N:L|")
        + "\nCopy each ref EXACTLY from before the | delimiter of a nonempty line. File indices start at 0. "
        f"{refs} No line ranges. No prefixes. "
        'Example format only: for line 0:4|text in file-0, use refs ["0:4"]. '
        "Allowed (decision,basis) pairs: PASS/evidence, FAIL/evidence, FAIL/omission, REVIEW/uncertain. "
        "For an omission set refs to an empty array. Use 1-3 short sentences in Chinese. "
        + "\nJSON object only. Use this schema exactly: "
        + json.dumps(cli_judge.Verdict.model_json_schema(), separators=(",", ":"))
    )
    req = dict(
        model=cfg["model"],
        **params,
        response_format={"type": "json_object"},
        stream=False,
        messages=[
            dict(role="system", content=system),
            dict(role="user", content=json.dumps(payload, ensure_ascii=False)),
        ],
    )
    api = client or httpx
    attempts = []
    response_ids = []
    for attempt in range(2):
        if halt is not None and halt.is_set():
            return result(
                "ERROR",
                f"本批{label}请求已暂停，恢复后仅重试异常项",
                route="Judge",
                attempts=attempts,
                response_ids=response_ids,
            )
        if attempt and attempts[0] in (
            "ValueError",
            "IndexError",
            "ValidationError",
            "JSONDecodeError",
        ):
            req["messages"][0]["content"] = (
                system
                + "\nThe previous output failed validation. Copy only visible N:L identifiers exactly. Verify that none refer to blank lines, and that the decision and basis are an allowed pair. Output valid JSON only."
            )
        try:
            response = api.post(
                cfg["endpoint"] + "/chat/completions",
                json=req,
                headers={"Authorization": "Bearer " + token},
                timeout=120,
                follow_redirects=False,
            )
            if archive:
                response_ids.append(
                    judge_archive.capture(
                        response, cfg, item["id"], docs, attempt + 1, secret=token
                    )
                )
            response.raise_for_status()
            opinion = decode_response(
                response.content, item["id"], docs, unique, experiment, prefix
            )
            return dict(opinion, attempts=attempts + ["ok"], response_ids=response_ids)
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            attempts.append(f"HTTP {status}")
            if status in (401, 402, 403, 404, 429):
                if halt is not None:
                    halt.set()
                break
            if status < 500:
                break
        except (
            httpx.HTTPError,
            TypeError,
            AttributeError,
            KeyError,
            ValueError,
            IndexError,
            OverflowError,
            RecursionError,
        ) as exc:
            attempts.append(type(exc).__name__)
    return result(
        "ERROR",
        label + "请求或证据校验失败，待复核 · " + attempts[-1],
        route="Judge",
        attempts=attempts,
        response_ids=response_ids,
    )


def decode_response(body, item_id, docs, unique, experiment, prefix):
    if len(body) > 256000:
        raise ValueError("oversize")
    obj = json.loads(body, object_pairs_hook=unique)
    choice = obj["choices"][0]
    msg = choice["message"]
    raw = msg["content"]
    if (
        choice.get("finish_reason") != "stop"
        or msg.get("tool_calls")
        or msg.get("function_call")
        or msg.get("refusal")
        or not isinstance(raw, str)
        or len(raw) > 12000
    ):
        raise ValueError("incomplete response")
    opinion = cli_judge.decode(raw, item_id, docs, unique, advisory_refs=experiment)
    usage = obj.get("usage") or {}
    counts = {
        k: usage[k]
        for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        if type(usage.get(k)) is int and usage[k] >= 0
    }
    resolved = obj.get("model")
    if experiment:
        details = usage.get("prompt_tokens_details")
        cached = details.get("cached_tokens") if isinstance(details, dict) else None
        hits = usage.get("prompt_cache_hit_tokens", usage.get("cached_tokens", cached))
        if type(hits) is int and 0 <= hits <= counts.get("prompt_tokens", -1):
            counts["cached_input_tokens"] = hits
    if isinstance(resolved, str) and "gpt" in resolved.lower():
        raise ValueError("unexpected response model")
    if isinstance(resolved, str) and re.fullmatch(prefix + r"[\w.:-]{1,95}", resolved):
        opinion["response_model"] = resolved
    return dict(opinion, usage=counts)


def replay(ident, item_id, docs, *, advisory_refs=False):
    """Parse one archived lines response locally. Do not write or promote a score."""
    from .judge import unique

    meta, body = judge_archive.read(ident, item_id, docs)
    prefixes = {"qwen-beijing": "qwen", "moonshot-cn": "kimi", "deepseek": "deepseek"}
    if (
        not 200 <= meta["status"] < 300
        or meta["redacted"]
        or meta["provider"] not in prefixes
    ):
        raise ValueError("该响应无法按行号协议重放")
    return decode_response(
        body, item_id, docs, unique, advisory_refs, prefixes[meta["provider"]]
    )
