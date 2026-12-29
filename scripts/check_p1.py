"""Read-only source checks. No model calls, no scoring overrides, no student rows exported."""

import csv
import io
import json
from collections import Counter
import yaml
from agenteval import benchmark as b


def rows(filename):
    return csv.DictReader(io.StringIO(b.material(filename).decode("utf-8-sig")))


def cohort():
    def roster(name):
        return {
            r["id_student"]: r
            for r in rows(name)
            if (r["code_module"], r["code_presentation"]) == ("AAA", "2014J")
        }

    people = roster("studentInfo.csv")
    registrations = roster("studentRegistration.csv")
    assert people.keys() == registrations.keys()
    tests = {
        r["id_assessment"]: (int(r["date"]), int(r["weight"]))
        for r in rows("assessments.csv")
        if r["code_module"] == "AAA"
        and r["code_presentation"] == "2014J"
        and r["assessment_type"] == "TMA"
        and int(r["date"]) <= 117
    }
    scores = {
        (r["id_student"], r["id_assessment"]): r
        for r in rows("studentAssessment.csv")
        if r["id_assessment"] in tests and r["id_student"] in people
    }
    active = {
        s
        for s, r in registrations.items()
        if not r["date_unregistration"] or int(r["date_unregistration"]) > 117
    }

    def present(s, k):
        return (s, k) in scores and int(scores[s, k]["date_submitted"]) <= 117

    missing = {k: {s for s in active if not present(s, k)} for k in tests}
    top = {s for s in active if sum(s in group for group in missing.values()) >= 2}
    late = sum((s, "1760") in scores for s in missing["1760"])
    edge = scores["2606802", "1760"]
    # In-memory sizing probe for one compact CSV representation only.
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id_student",
            "enrolled",
            *[f"{k}_{label}" for k in tests for label in ("record", "score", "banked")],
            "points",
            "risk",
            "final_result",
        ]
    )
    for s, p in people.items():
        fields = []
        total = 0
        for k, (_, weight) in tests.items():
            rec = scores[s, k] if present(s, k) else {}
            fields.extend([bool(rec), rec.get("score", ""), rec.get("is_banked", "")])
            if rec.get("score"):
                total += int(rec["score"]) * weight
        writer.writerow(
            [
                s,
                s in active,
                *fields,
                total / 100,
                "left" if s not in active else "priority" if s in top else "other",
                p["final_result"],
            ]
        )
    return dict(
        roster=len(people),
        assessments=tests,
        active=len(active),
        left=len(people) - len(active),
        left_withdrawn=sum(
            people[s]["final_result"] == "Withdrawn" for s in people.keys() - active
        ),
        complete=len(active - set.union(*missing.values())),
        missing_any=len(set.union(*missing.values())),
        missed={k: len(g) for k, g in missing.items()},
        later_submitted_tma03=late,
        high_priority=len(top),
        outcomes=dict(Counter(people[s]["final_result"] for s in top)),
        missed_first_failed=sum(
            people[s]["final_result"] == "Fail" for s in missing["1758"]
        ),
        missed_second_failed_or_left=sum(
            people[s]["final_result"] in ("Fail", "Withdrawn") for s in missing["1759"]
        ),
        blank_late=(edge["date_submitted"] == "180" and edge["score"] == ""),
        sample_csv_chars=len(buf.getvalue()),
    )


def check():
    tasks = b.catalog()
    metrics = json.loads(b.material("api_usage_metrics.json"))
    spec = yaml.safe_load(b.material("taskflow_openapi_v2_extract.yaml"))
    events = spec["paths"]["/webhooks"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]["properties"]["events"]["items"]["enum"]
    deliveries = json.loads(b.material("webhook_delivery_log.json"))[
        "webhook_delivery_log"
    ]["deliveries"]
    gaps = [r for r in rows("doc_audit_tracker.csv") if r["has_error_codes"] == "N"]
    return dict(
        revision=b.MANIFEST["revision"],
        sources={
            k: dict(
                split=t["split"],
                task_id=t["task_id"],
                files=len(t["files"]),
                groups=len(t["groups"]),
                conditions=sum(len(g["items"]) for g in t["groups"]),
                weight=sum(g["weight"] for g in t["groups"]),
                input_hash=t["input_hash"],
                rubric_hash=t["rubric_hash"],
            )
            for k, t in tasks.items()
        },
        S=cohort(),
        T=dict(
            paths=len(yaml.safe_load(b.material("petstore_openapi.yaml"))["paths"]),
            changes=metrics["breaking_change_impact"],
            error_rates={
                x["endpoint"]: x["error_rate_pct"]
                for x in metrics["endpoint_usage"]
                if x["endpoint"]
                in ("POST /pet", "DELETE /store/order/{orderId}", "PUT /pet")
            },
        ),
        F=dict(
            paths=len(spec["paths"]),
            defined_events=len(events),
            observed_only={
                r["delivery_id"]: r["event"]
                for r in deliveries
                if r["event"] not in events
            },
            no_error_docs=[r["http_method"] + " " + r["endpoint"] for r in gaps],
        ),
    )


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, ensure_ascii=False))
