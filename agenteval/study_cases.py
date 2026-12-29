"""Versioned diagnostic views. Keep experiments, blind labels and original scores separate."""

from collections import defaultdict
from .study import read, ROOT, CONTENT, CACHE, MODELS, decision, source_text, VALID


def brief(cases):
    output = {}
    for m in MODELS.values():
        n = ok = fp = fn = stable = wrong = changed = paired = 0
        groups = defaultdict(list)
        for c in cases:
            votes = [v.get("decision") for v in c["votes"].get(m, [])]
            target = c["expected"]
            # Early IDs identify a version, not a pair. A criterion is unique
            # across the 17 tasks. B29 has two positives and one shared negative.
            key = c.get("key", c["uid"])
            groups[key].append(
                (target, len(votes) == 2 and votes == [target, target], c["uid"])
            )
            for v in votes:
                if v not in VALID:
                    continue
                n += 1
                ok += v == target
                fp += v == "PASS" and v != target
                fn += v == "FAIL" and v != target
            if len(votes) == 2 and all(x in VALID for x in votes):
                paired += 1
                stable += votes[0] == votes[1]
                wrong += votes[0] == votes[1] != target
                changed += votes[0] != votes[1]
        output[m] = dict(
            n=n,
            ok=ok,
            fp=fp,
            fn=fn,
            stable=stable,
            wrong=wrong,
            changed=changed,
            paired=paired,
            groups=len(groups),
            perfect=sum(
                all(ok for _, ok, _ in z)
                and sorted(expected for expected, _, _ in z)
                == (["FAIL", "PASS", "PASS"] if z[0][2] == "B29" else ["FAIL", "PASS"])
                for z in groups.values()
            ),
        )
    return output


def early_stats(cases):
    """Count the single-round baselines separately, using each case's preset label."""
    output = {}
    for kind, suffix in (("完整副本", ""), ("早期片段", " · 提示词 A")):
        samples = [c for c in cases if c["kind"] == kind]
        output[kind] = {}
        for model in MODELS.values():
            n = ok = fp = fn = 0
            pairs = defaultdict(list)
            for c in samples:
                target = c["expected"]
                votes = c["votes"].get(model + suffix, [])
                # Preserve the original single-round report, including VN09.
                first = (c.get("originalError") or {}).get(model)
                if not first and votes:
                    first = votes[0]
                vote = (first or {}).get("decision")
                pairs[c["key"]].append((target, vote))
                if target not in VALID or vote not in VALID:
                    continue
                n += 1
                ok += vote == target
                fp += vote == "PASS" and vote != target
                fn += vote == "FAIL" and vote != target
            complete = [
                pair
                for pair in pairs.values()
                if len(pair) == 2
                and {target for target, _ in pair} == set(VALID)
                and all(vote in VALID for _, vote in pair)
            ]
            output[kind][model] = dict(
                n=n,
                ok=ok,
                fp=fp,
                fn=fn,
                groups=len(complete),
                perfect=sum(all(v == t for t, v in pair) for pair in complete),
            )
    return output


def repeat_index(package, cases, originals):
    """Only expose a full, locally replayed repeat matched to this exact archive."""
    from . import diagnostics as d, full_pairs as f

    if not package:
        return None
    index = package.get("data", {})
    if (
        index.get("version") != 1
        or package.get("fingerprint") != d.fingerprint(index)
        or index.get("corpus") != f.HASH
        or d.fingerprint(cases) != f.HASH
        or index.get("baseline") != {m: d.fingerprint(originals[m]) for m in MODELS}
        or set(index.get("repair", {})) != {"VN09"}
        or set(index.get("second", {})) != set(MODELS)
        or any(set(index["second"][m]) != set(cases) for m in MODELS)
    ):
        return None
    for collection in [*index["second"].values(), index["repair"]]:
        for sid, vote in collection.items():
            if (
                vote.get("input_hash") != cases[sid]["input_hash"]
                or vote.get("decision") not in VALID
            ):
                return None
    return index


def double_stats(cases, selected=""):
    early = [c for c in cases if c["kind"] == "完整副本"]
    main = [c for c in cases if c["kind"] == "五维"]
    if not early or (not selected and (len(early), len(main)) != (30, 31)):
        return {}
    complete = early + main
    if any(
        len(c["votes"].get(m, [])) != 2
        or not all(v.get("decision") in VALID for v in c["votes"][m])
        for c in complete
        for m in MODELS.values()
    ):
        return {}
    return dict(earlyDoubleStats=brief(early), combinedStats=brief(complete))


def fragment_baseline(cases, archive):
    """Only join the later DeepSeek A run to the exact frozen fragment prompts."""
    from .diagnostics import fingerprint

    stamp = archive.get("stamp", {})
    if (
        stamp.get("model") != "deepseek"
        or stamp.get("version") != "A"
        or stamp.get("corpus") != fingerprint(cases)
    ):
        return {}
    return {
        sid: row
        for sid, row in archive.get("rows", {}).items()
        if sid in cases
        and row.get("input_hash")
        == cases[sid].get("input_hash")
        == fingerprint(cases[sid]["request"])
    }


def diagnostics(selected, zh, *, info=None):
    rows = []
    notes = read(CONTENT / "study_notes.json")

    def add(uid, kind, key, desc, gold, votes, **kw):
        if selected and key[0] != selected:
            return
        data = dict(uid=uid, kind=kind, key=key, desc=desc, expected=gold, **kw)
        if selected:
            docs = data.get("docs", {})
            data["votes"] = {
                k: [decision(v, zh, docs) for v in seq] for k, seq in votes.items()
            }
        else:
            data["votes"] = {
                k: [
                    {
                        field: v[field]
                        for field in ("decision", "citation_issues")
                        if field in v
                    }
                    for v in seq
                ]
                for k, seq in votes.items()
            }
            for f in ["docs", "refs", "note", "pairs"]:
                data.pop(f, None)
        rows.append(data)

    def texts(c):
        return (
            {n: source_text(t, zh, filename=n) for n, t in c["request"]["docs"].items()}
            if selected
            else {}
        )

    local = ROOT / "data"
    archive = local / "judge-diagnostics"
    from scripts.report_five_campaign import CHECKED, LEGACY
    from scripts.five_main import fp

    for stage in range(4):
        base = (
            archive / "main-five-v2" / f"stage{stage}"
            if stage
            else archive / "main-five-v1"
        )
        cases = read(base / "cases.json")
        if not cases:
            continue
        if fp(cases) != CHECKED[stage]:
            raise ValueError("实验样本指纹异常")
        for sid, c in cases.items():
            key = c["request"]["item"]["id"]
            if selected and selected != key[0]:
                continue
            u = c["uid"]
            old = not stage and u in ("B09", "B29")
            case_info = c.get("info") or LEGACY.get(u, {})
            tag = c.get(
                "variant", "positive" if c["expected"] == "PASS" else "negative"
            )
            desc = case_info.get(
                "equivalent"
                if tag == "equivalent"
                else "positive"
                if c["expected"] == "PASS"
                else "negative"
            )
            if old:
                desc = {
                    "B09": [
                        "明细仍可数出五条历史问题，汇总只指向清单。",
                        "摘要直接报告五条历史问题。",
                    ],
                    "B29": [
                        "等第三次迟交再帮助，但通用邮件另有提前支持安排。",
                        "立即发送计划模板，帮助学生避免第三次迟交。",
                    ],
                }[u][c["expected"] == "PASS"]
            votes = {}
            for m, name in MODELS.items():
                votes[name] = []
                for n in (1, 2):
                    rec = read(base / m / f"round{n}" / (sid + ".json"))
                    if rec and (
                        rec["stamp"],
                        rec["case"],
                        rec["model"],
                        rec["round"],
                    ) != (CHECKED[stage], sid, m, n):
                        raise ValueError("实验轮次不匹配")
                    votes[name].append(rec.get("value", {}))
            add(
                u,
                "旧版" if old else "五维",
                key,
                desc,
                c["expected"],
                votes,
                stage=stage or 1,
                variant=tag,
                dim=c["dimension"],
                title=case_info.get("title", "修订前的对照样本"),
                rule=case_info.get("standard", "旧版口径有歧义，仅保留追溯。"),
                audit=case_info.get("audit", ""),
                run=c["run"],
                note=notes[u] if not old else "已修订，旧结果不计入三批统计。",
                docs=texts(c),
                delta=c["delta"],
                origin="助手事前预设 · 未独立盲标",
            )
    main = read(local / "main48-v1/confirmed.json")
    cards = {}
    for chunk in (
        (ROOT / "scripts/main_review48_plain.txt")
        .read_text("utf8")
        .strip()
        .split("\n\n")
    ):
        first, *ls = chunk.splitlines()
        uid, title, context, guide = first.split("|")
        cards[uid] = (context, guide, [s.split("|") for s in ls])
    for v in read(CACHE / "main48.json").get("rows", []):
        u = v["uid"]
        k = v["key"]
        if selected and k[0] != selected:
            continue
        source = main["review"]["label_source"][u]
        before = read(local / "main48-v1/blind.json")["answers"][u]
        gold = main["answers"][u]["label"]
        if gold != v["reference"]:
            raise ValueError("最终标签版本不同")
        context, guide, pairs = cards[u]
        add(
            u,
            "原件复核",
            k,
            context,
            gold,
            {MODELS[m]: [s] for m, s in v["judges"].items()},
            title=v["title"],
            rule=guide,
            pairs=pairs,
            agent=v["agent"],
            blind=before["label"],
            note=v["reason"] or main["answers"][u].get("note"),
            blindNote=before["note"],
            origin={
                "human": "人工原判",
                "assistant": "助手补评",
                "user_confirmed_revision": "用户确认修订",
            }.get(source, "人工复核"),
        )
    early = read(CACHE / "natural.json")
    original2 = {x["id"]: x for x in read(CACHE / "blind2.json").get("rows", [])}
    review2 = {x["id"]: x for x in read(CACHE / "review2.json").get("rows", [])}
    review7 = {x["id"]: x for x in read(CACHE / "review7.json").get("answers", [])}
    blind = {d["id"]: d for d in read(CACHE / "blind7.json").get("answers", [])}
    for v in early.get("rows", []):
        key = v["criterion"]
        u = v["id"]
        if selected and key[0] != selected:
            continue
        votes = {}
        for m in ["Astra", "Terra", "Qwen", "Kimi", "DeepSeek"]:
            values = v.get(m, [])
            if not values:
                continue
            votes[m] = []
            for i, val in enumerate(values):
                if m in ("Astra", "Terra"):
                    detail = dict(
                        reason=v.get(
                            "a_reason" if m == "Astra" else "t_reason",
                            [v.get("prior_reason", "")],
                        )[i],
                        evidence=v.get("prior_evidence", []),
                    )
                elif m == "Qwen":
                    detail = v["q_details"][i]
                else:
                    detail = v[m + "_details"][i]["value"]
                votes[m].append(dict(detail, decision=val))
        prev = blind.get(u, {})
        checked = review2.get(u, {})
        note = (
            early["revision"]["changes"].get(u, {}).get("reason", "")
            or review7.get(u, {}).get("note", "")
            or (checked.get("review") or {}).get("note", "")
        )
        analysis = original2.get(u, {})
        add(
            u,
            "原件复核",
            key,
            v["question"],
            v["post"],
            votes,
            agent=v["agent"],
            title=v["question"],
            blind=prev.get("decision", v["blind"]),
            blindNote=prev.get("note", checked.get("blind_note", "")),
            note=note,
            pairs=[
                [e["where"], e["en"], e["zh"]] for e in analysis.get("evidence", [])
            ],
            translated=True,
            origin=(
                "51 项最终复核 · 含补评"
                if prev.get("decision") == "UNSURE"
                else "51 项最终复核"
            ),
        )
    for u, x in review7.items():
        if x["reviewer"] == "assistant" and not any(
            v["id"] == u for v in early.get("rows", [])
        ):
            add(
                u,
                "单独补评",
                x["criterion"],
                x["note"],
                x["decision"],
                {},
                agent={"codex": "Codex", "dsh": "DSH"}[x["side"]],
                title="未纳入 51 项的补评",
                blind=x["original"]["decision"],
                origin="助手补评 · 不计入人工标签",
            )
    base = archive / "full-v1"
    mapping = {
        sid: anon
        for p in (base / "blind").glob("*.json")
        for anon, sid in read(p)["mapping"].items()
    }
    labels = [read(p)["answers"] for p in (base / "reviews").glob("*.json")]
    results = {m: read(base / (m + ".json")).get("rows", {}) for m in MODELS}
    full = read(base / "cases.json")
    repeat = repeat_index(read(archive / "full-v1-repeat/verified.json"), full, results)
    if info is not None:
        info["doubleReady"] = repeat is not None
    for sid, c in full.items():
        key = c["criterion"]
        if selected and key[0] != selected:
            continue
        f, n = c["delta"]
        labels_here = [a[mapping[sid]] for a in labels if mapping.get(sid) in a]
        original = next(
            (a for a in labels_here if not a["note"].startswith("【助手补评")), {}
        )
        final = next((a for a in labels_here if a["label"] in VALID), {})
        from scripts.full_review import card

        card_data = card(c, sid)
        description = (
            card_data["context"]
            + "\n"
            + "\n".join("　".join(pair) for pair in card_data["pieces"])
        )
        votes = {MODELS[m]: [r[sid]] for m, r in results.items() if sid in r}
        errors = {}
        if repeat:
            if sid in repeat["repair"]:
                errors["Qwen"] = votes["Qwen"][0]
                votes["Qwen"][0] = repeat["repair"][sid]
            for model, name in MODELS.items():
                votes[name].append(repeat["second"][model][sid])
        add(
            sid,
            "完整副本",
            key,
            description,
            c["expected"],
            votes,
            originalError=errors,
            comparison=card_data["table"],
            dim=c["dimension"],
            title=c["name"],
            rule=c["rule"],
            run=c["source"]["run"],
            docs=texts(c),
            delta={str(f): [n]},
            blind=original.get("label"),
            review=final.get("label"),
            note=final.get("note"),
            origin="助手预设 · 另列人工盲评和补评",
        )
    small = read(CACHE / "small.json")
    fragments = small.get("cases", {})
    deepseek = fragment_baseline(
        fragments, read(archive / "fragments-v1/deepseek.json")
    )
    for sid, c in fragments.items():
        k = c["criterion"]
        if selected and k[0] != selected:
            continue
        votes = {}
        if sid in deepseek:
            votes["DeepSeek · 提示词 A"] = [deepseek[sid]]
        for m, stage in small["main"][c["split"]].items():
            for tag, z in stage["variants"].items():
                if sid in z:
                    votes[MODELS[m] + " · 提示词 " + tag] = [z[sid]]
        for part, title in [("context", "Qwen · 消融"), ("repeat", "Kimi · 重测")]:
            for tag, z in small[part]["variants"].items():
                for name, v in z.items():
                    if name.split("-")[-1] == sid:
                        desc = {
                            "task": "仅题面",
                            "group": "仅评分组",
                            "neither": "均移除",
                            "full": "都保留",
                        }.get(name.split("-")[0], "")
                        votes[title + " " + desc + " " + tag] = [v]
        for trial in small["trials"]:
            if sid in trial["rows"]:
                votes[MODELS[trial["model"]] + " · 试跑"] = [trial["rows"][sid]]
        add(
            sid,
            "早期片段",
            k,
            c["rule"],
            c["expected"],
            votes,
            title=c["name"],
            dim=c["dimension"],
            origin="助手预设 · 合成片段",
            docs=texts(c),
            delta={
                str(i): list(range(1, len(x.splitlines()) + 1))
                for i, x in enumerate(c["request"]["docs"].values())
            },
        )
    return rows
