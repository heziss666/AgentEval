"""Verify frozen real-run coverage without running agents or accepting ratings."""

import argparse
import json
from . import reports, scoring
from .store import Store, score_stamp


def audit(db, eid):
    pairs = [(r, s) for r, s in reports.latest(db, eid) if r["attempt"] == 1]
    cells = []
    for r, s in pairs:
        task = json.loads(r["snapshot"])
        required = scoring.criteria(task)
        docs = db.docs(r["id"])
        items = s["items"] if s else {}
        events = db.events(r["id"])
        checks = {
            "live": r["mode"] == "live" and r["state"] == "succeeded",
            "trace": bool(r["session_id"] and r["trace_status"] == "ready" and events),
            "archive": bool(docs) and not db.unreadable(r["id"]),
            "complete": bool(
                s
                and s["state"] == "finished"
                and set(required) == set(items)
                and s["summary"]["score"] is not None
            ),
            "configuration": bool(
                s and s["fingerprint"] == score_stamp(r, json.loads(s["config"]))
            ),
        }
        refs = 0
        valid = True
        for item in items.values():
            if not item["reason"].strip():
                valid = False
            for ref in item["evidence"]:
                lines = docs.get(ref["file"], "").splitlines()
                start, end = ref["line_start"], ref["line_end"]
                valid &= bool(
                    1 <= start <= end <= len(lines)
                    and ref["quote"].strip()
                    and ref["quote"] in "\n".join(lines[start - 1 : end])
                )
                refs += 1
            if not item["evidence"] and not item.get("review"):
                valid &= (
                    item.get("basis") == "omission"
                    and item["decision"] == "FAIL"
                    and item.get("checked")
                    == {k: len(t.splitlines()) for k, t in docs.items()}
                )
        checks["evidence"] = valid
        cells.append(
            dict(
                task=r["task"],
                agent=r["agent"],
                version=s["id"] if s else None,
                expected=len(required),
                done=s["summary"]["done"] if s else 0,
                score=s["summary"]["score"] if s else None,
                reviewed=sum(bool(i.get("review")) for i in items.values()),
                overrides=sum(i["machine"] != i["decision"] for i in items.values()),
                citations=refs,
                events=len(events),
                checks=checks,
            )
        )
    comp = reports.compare(db, eid)
    expected = {
        (task, agent)
        for task in {r["task"] for r, s in pairs}
        for agent in ["codex", "dsh"]
    }
    complete = bool(
        pairs
        and len(pairs) == len(expected)
        and {(r["task"], r["agent"]) for r, s in pairs} == expected
        and comp["planned"] == comp["paired"]
        and all(all(c["checks"].values()) for c in cells)
    )
    return dict(
        experiment=eid,
        paired_coverage_ok=complete,
        p0_coverage_ok=complete and {"B", "G"}.issubset(comp["keys"]),
        comparison=comp["agents"],
        cells=cells,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="核验首次尝试、已冻结交付、判定覆盖和引用位置"
    )
    parser.add_argument("experiment")
    data = audit(Store(), parser.parse_args().experiment)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    raise SystemExit(0 if data["paired_coverage_ok"] else 1)
