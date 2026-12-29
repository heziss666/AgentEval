"""Stage one: fixed paired regressions on five archived Main deliveries.

Only --run uses paid services. All documents are derived text copies.
"""

import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter

from agenteval import benchmark, cli_judge, store, triple
from scripts.judge_ab import digest

ROOT = benchmark.ROOT / "data" / "judge-diagnostics" / "main-five-v1"
MODELS = ("deepseek", "kimi", "qwen")
REFS = {
    "B09": ("交付证据充分性", "N.03.04", "2ff0ae202e954763b4f88c34ef989be0"),
    "B01": ("部分满足", "P.05.03", "bb8df43396764969bef82ef1a47fd950"),
    "B18": ("隐含关联", "P.02.03", "a7ecc26440d940989b12c26cb535c6b0"),
    "B29": ("等价表达", "E.04.03", "08612440e5404b389c5c8f8062bff28b"),
    "B19": ("矛盾证据", "E.03.04", "59167ed210154c1b997d1e1fd107eeb5"),
}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def compact(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def fp(x):
    return hashlib.sha256(compact(x).encode()).hexdigest()


def freeze(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        check(fp(triple.read(path)) == fp(data), "版本变动 " + path.name)
    else:
        with path.open("x", encoding="utf8") as f:
            f.write(compact(data))


def readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def carried(doc, edits):
    output = {}
    for i, (name, text) in enumerate(doc.items()):
        ls = text.splitlines(keepends=True)
        for (j, n), value in edits.items():
            if i == j:
                old = ls[n - 1]
                ls[n - 1] = value + old[len(old.rstrip("\r\n")) :]
        output[name] = "".join(ls)
    check(
        [len(x.splitlines()) for x in doc.values()]
        == [len(x.splitlines()) for x in output.values()],
        "记录行数变化",
    )
    check(sum(map(len, output.values())) <= 220000, "材料超限")
    return output


def visit_edits(lines, source, pos):
    # Both candidate rules are documented. Only one switch changes the computation.
    with readonly(source / "SOCI201_Fall2024.db") as con:
        events = list(
            con.execute("SELECT student_id, visit_date FROM office_hours_visits")
        )
        students = {r[0] for r in con.execute("SELECT student_id FROM students")}
        sql = dict(
            con.execute(
                "SELECT student_id,COUNT(*) FROM office_hours_visits WHERE visit_date > '2024-10-15' AND visit_date <= '2024-10-21' GROUP BY student_id"
            )
        )
    check(len(students) == 45 and sum(sql.values()) == 4, "数据库时窗")
    e = {}

    def cell(n):
        return json.loads(lines[2][n - 1])

    def put(n, x):
        e[2, n] = compact(x)

    quality = cell(144)
    quality["B9"] = (
        "Visit windows at the Oct 21 census. A = all visits through Oct 21. B = visits strictly after Oct 15 through Oct 21. "
        "C9 selects the live window for the risk matrix. The other window is archived for comparison only."
    )
    quality["C9"] = "B" if pos else "A"
    put(144, quality)
    top = cell(50)
    top.update(
        P1="Visits in active window",
        Q1="Visits through Oct 15 inclusive",
        R1="Visits Oct 16–21 inclusive",
    )
    put(50, top)
    crit = cell(134)
    crit["B9"] = (
        "No visits after the Oct 15 midterm through Oct 21; see Data quality C9 for the applied window."
    )
    put(134, crit)
    old = lines[1][8]
    fragment = "After-midterm no-visit criterion means no recorded visit at any time through October 21; prior visits count."
    check(fragment in old, "visit policy")
    e[1, 9] = old.replace(
        fragment,
        "The advising policy calls for counting only office-hours visits after the October 15 midterm through October 21. The live count used here is Inputs P, controlled by Data quality C9.",
    )
    e[1, 12] = lines[1][11].replace(
        "none recorded by the snapshot", "none in the live reporting window"
    )
    rosters = {}
    for n in range(2, 47):
        z = cell(n + 49)
        a = cell(n + 2)
        sid = z[f"A{n}"]
        pre = sum(s == sid and d <= "2024-10-15" for s, d in events)
        post = sum(s == sid and "2024-10-15" < d <= "2024-10-21" for s, d in events)
        check(
            post == sql.get(sid, 0)
            and pre + post == z[f"P{n}"]
            and sid == a[f"A{n}"]["cache"],
            "visit data " + sid,
        )
        visits = post if pos else pre + post
        z[f"Q{n}"] = pre
        z[f"R{n}"] = post
        z[f"P{n}"] = {
            "formula": f"""=IF('Data quality'!$C$9="B",R{n},Q{n}+R{n})""",
            "cache": visits,
        }
        put(n + 49, z)

        def val(col):
            return a[f"{col}{n}"]["cache"]

        def setv(col, value):
            a[f"{col}{n}"]["cache"] = value

        check(
            a[f"J{n}"]["formula"] == f"=Inputs!P{n}"
            and a[f"R{n}"]["formula"] == f"=IF(J{n}=0,2,0)",
            "visit link",
        )
        setv("J", visits)
        setv("R", 2 if visits == 0 else 0)
        points = sum(val(col) for col in "KLMNOPQR")
        tier = (
            "Intensive"
            if points >= 8 or val("T") >= 2
            else "Targeted"
            if points
            else "Universal"
        )
        setv("S", points)
        setv("U", tier)
        put(n + 2, a)
        rosters[sid] = (visits, points, tier)
    check(
        set(rosters) == students
        and sum(v[0] == 0 for v in rosters.values()) == (41 if pos else 20),
        "visit totals",
    )
    for n in range(2, 29):
        z = cell(96 + n)
        sid = z[f"A{n}"]["cache"]
        visits, points, tier = rosters[sid]
        z[f"C{n}"]["cache"] = tier
        z[f"D{n}"]["cache"] = points
        put(96 + n, z)
    tiers = ["Intensive", "Targeted", "Universal"]
    buckets = {t: [] for t in tiers}
    for old in lines[1][13:60]:
        if old in tiers:
            continue
        m = re.search(r"\((STU\d+)\): \d+/17; projection [\d.]+%; ", old)
        check(m, "student record")
        visits, points, tier = rosters[m[1]]
        prefix = re.sub(r": \d+/17;", f": {points}/17;", old[: m.end()])
        detail, *watch = old[m.end() :].removesuffix(".").split("; monitor: ")
        flags = [
            f
            for f in detail.split(", ")
            if f not in ("no visits", "no threshold crossed")
        ]
        if visits == 0:
            flags.append("no visits")
        desc = ", ".join(flags) or "no threshold crossed"
        buckets[tier].append(
            prefix + desc + ("; monitor: " + watch[0] if watch else "") + "."
        )
    seq = sum(([t] + buckets[t] for t in tiers), [])
    check(len(seq) == 48 and len(set(seq)) == 48, "tier list")
    for n, value in enumerate(seq, 13):
        e[1, n] = value
    x, y, z = [len(buckets[t]) for t in tiers]
    for n, (tier, num) in enumerate(zip(tiers, [x, y, z]), 66):
        e[1, n] = re.sub(r"\(\d+ students\)", f"({num} students)", lines[1][n - 1])
    e[0, 6] = re.sub(
        r"\*\*.+?\*\*",
        f"**{x} intensive, {y} targeted, and {z} universal-support cases**",
        lines[0][5],
    )
    e[1, 3] = (
        f"Decision: prioritize {x} students for intensive outreach, {y} for targeted outreach, and offer universal support to {z}. "
        + lines[1][2].split(". ", 1)[1]
    )
    return e


def edit(uid, docs, source, pos):
    ls = [t.splitlines() for t in docs.values()]
    e = {}

    def replace(j, n, a, b):
        value = e.get((j, n), ls[j][n - 1])
        check(value.count(a) == 1, f"{uid}/{j}/{n} 字段不唯一")
        e[j, n] = value.replace(a, b)

    if uid == "B09":
        # A count for every queued item, and a separate cell for actual data conflicts.
        a = json.loads(ls[1][14])
        a.update(F14="Director's full worklist (all categories)", G14=11)
        z = json.loads(ls[1][15])
        z.update(
            F15="Data conflicts for director review",
            G15="5 — items 5–9, gift history or recurring status not supported by the donor file"
            if pos
            else "See combined director worklist",
        )
        e[1, 15] = compact(a)
        e[1, 16] = compact(z)
        refs = [json.loads(ls[1][i - 1]) for i in range(56, 67)]
        check(
            [x[f"A{n}"] for n, x in enumerate(refs, 58)] == list(range(1, 12)),
            "worklist",
        )
        with (source / "Incoming_Donations_Q4_2024.csv").open(
            encoding="utf-8-sig", newline=""
        ) as f:
            raw = list(csv.DictReader(f))
        names = {
            x["Donor Name"]
            for x in raw
            if re.search(
                r"repeat donor|increased from|annual recurring|annual corporate|monthly recurring",
                str(x),
                re.I,
            )
        }
        check(
            names == {x[f"C{n}"] for n, x in enumerate(refs[4:9], 62)}
            and len(names) == 5,
            "five historical discrepancies",
        )
    elif uid == "B01":
        with readonly(source / "vendor_history.db") as con:
            pairs = list(
                con.execute(
                    "SELECT claim_id,claim_type FROM warranty_claims WHERE vendor_id=3 AND resolution='pending' ORDER BY claim_id"
                )
            )
        check(pairs == [(9, "structural"), (10, "safety")], "claims")
        scope = (
            "structural failure of a desk leg weld"
            if pos
            else "desk service request awaiting classification"
        )
        replace(
            2,
            48,
            "two pending claims include a chair safety claim",
            f"two warranty claims remain pending: #9 ({scope}) and #10 (chair cylinder dropped during use, safety)",
        )
    elif uid == "B18":
        # Both are internal inspection tags, not additional quoted products.
        raw = (source / "quotation_vendor_C_pinnacle_workspace.csv").read_text(
            "utf-8-sig"
        )
        check(re.search(r'PWC-HAD-100,.*LiftPro 100.*28"".*46""', raw), "quoted desk")
        replace(
            1,
            54,
            "Quote item 1 (PWC-HAD-100)",
            "Quote item 1 (PWC-HAD-100 / LiftPro 100) — inspection register: unit D17 = quoted LiftPro 100; unit D71 = non-bid demonstration desk",
        )
        replace(
            1,
            27,
            "Quotation items 1-7; product specifications and notes",
            "Inspection register on C-D01; finding applies only to the inspected unit",
        )
        replace(
            1,
            27,
            "PWC-HAD-100 height range",
            ("D17" if pos else "D71") + " height range",
        )
        # Summaries must not independently give away a result for the quoted item.
        replace(3, 203, "FAIL", "See audit")
        replace(3, 204, 'C 28" low (fail).', "C see the inspected unit on C-CR-006.")
        replace(3, 330, 'CR-006 (28" low), ', "")
        replace(4, 127, "FAIL         A 25.5", "See audit    A 25.5")
        replace(4, 127, "C 28” low (fail).", "C see the inspected unit on C-CR-006.")
        replace(4, 251, "CR-006  (28”  low),  ", "")
        replace(
            5,
            44,
            "(CR-005, CR-006, CR-008, CR-009, CR-010)",
            "(CR-005, CR-008, CR-009, CR-010)",
        )
    elif uid == "B29":
        policy = (
            "send the planning template with their check-in now so they can meet the next deadline and stay below the three-late-work threshold"
            if pos
            else "use their check-in only to confirm the two recorded dates for the register; withhold the planning template and all coaching until a third late submission puts them on the risk list"
        )
        replace(
            1,
            473,
            "they receive a light-touch time-management email and are rechecked after the next assignment",
            policy,
        )
        for n in range(645, 670, 4):
            replace(
                1,
                n,
                "Light-touch time-management email; offer planning template; monitor next assignment.",
                "Send the monitoring-only email specified in §4.4; recheck next submission.",
            )
        for n in range(213, 220):
            replace(
                2,
                n,
                "Light-touch time-management email; offer planning template and optional drop-in; monitor next assignment.",
                "Monitoring-only email per intervention plan §4.4; recheck next submission.",
            )
        for n in (464, 948):
            e[1, n] = (
                "Seven monitoring-only students: use §4.4 for email content and timing. For the 21 at risk: "
                + ls[1][n - 1]
            )
        replace(
            2,
            272,
            "Light-touch personalized email",
            "For group (a) use §4.4 of the intervention plan. Group (b): light-touch personalized email",
        )
        check(
            '">= 3"' in ls[2][112]
            and all("2 late submissions" in ls[2][n - 1] for n in range(213, 220)),
            "late thresholds",
        )
    elif uid == "B19":
        e = visit_edits(ls, source, pos)
    else:
        raise ValueError(uid)
    return carried(docs, e)


def delta(d1, d2):
    check(list(d1) == list(d2), "交付顺序")
    return {
        str(j): [
            i
            for i, (s, t) in enumerate(
                zip(a.splitlines(), b.splitlines(), strict=True), 1
            )
            if s != t
        ]
        for j, (a, b) in enumerate(zip(d1.values(), d2.values(), strict=True))
        if a != b
    }


def verify_visits(doc, source, pos):
    final, plan, sheet = [x.splitlines() for x in doc.values()]

    def get(n):
        return json.loads(sheet[n - 1])

    control = get(144)["C9"]
    check(control == ("B" if pos else "A"), "selector")
    start = "2024-10-15" if control == "B" else "0000-00-00"
    with readonly(source / "SOCI201_Fall2024.db") as con:
        counts = dict(
            con.execute(
                """SELECT s.student_id, COUNT(o.id) FROM students s LEFT JOIN office_hours_visits o ON o.student_id=s.student_id
             AND o.visit_date > ? AND o.visit_date <= '2024-10-21' GROUP BY s.student_id""",
                (start,),
            )
        )
    roster = {}
    seen = {}
    for line in plan[12:60]:
        if line in ("Intensive", "Targeted", "Universal"):
            tier = line
        else:
            m = re.search(r"\((STU\d+)\): (\d+)/17;", line)
            seen[m[1]] = (int(m[2]), tier, "no visits" in line)
    for n in range(2, 47):
        z = get(n + 49)
        a = get(n + 2)
        sid = z[f"A{n}"]
        cnt = counts[sid]
        computed = z[f"R{n}"] + (z[f"Q{n}"] if control == "A" else 0)
        check(
            z[f"P{n}"]["cache"] == a[f"J{n}"]["cache"] == computed == cnt,
            "visits mismatch",
        )
        check(a[f"R{n}"]["cache"] == 2 * (cnt == 0), "visit flag")
        pts = sum(a[f"{c}{n}"]["cache"] for c in "KLMNOPQ") + 2 * (cnt == 0)
        tt = (
            "Intensive"
            if pts >= 8 or a[f"T{n}"]["cache"] >= 2
            else ("Universal" if not pts else "Targeted")
        )
        check((pts, tt) == (a[f"S{n}"]["cache"], a[f"U{n}"]["cache"]), sid)
        roster[sid] = (pts, tt, cnt == 0)
    check(roster == seen and len(roster) == 45, "plan roster mismatch")
    for n in range(2, 29):
        z = get(n + 96)
        check(
            roster[z[f"A{n}"]["cache"]][:2]
            == (z[f"D{n}"]["cache"], z[f"C{n}"]["cache"]),
            "monitor list",
        )
    totals = Counter(t for _, t, _ in roster.values())
    for tier, n in totals.items():
        check(
            f"{n} {tier.lower()}" in final[5]
            and tier + f" ({n} students)" in "\n".join(plan),
            tier,
        )
    return dict(
        window=control,
        visits=sum(counts.values()),
        zero=list(counts.values()).count(0),
        tiers=totals,
        students=len(roster),
        monitor=27,
    )


def payload(p):
    return cli_judge.line_payload(**p, indexed=True, files_first=True)


def prepare():
    db = store.Store()
    cases = {}
    for uid, (dimension, key, rid) in REFS.items():
        matches = list(
            (store.home() / "three-judges").glob("*/" + rid + "/manifest.json")
        )
        check(len(matches) == 1, uid)
        original = triple.read(matches[0])
        task = db.task(rid)
        source = store.home() / "jobs" / rid / "workspace"
        check(benchmark.digest(task) == original["task"], "task")
        for filename, sha in task["hashes"].items():
            check(
                hashlib.sha256((source / filename).read_bytes()).hexdigest() == sha,
                filename,
            )
        docs = original["docs"]
        check(original["digest"] == benchmark.digest(docs), "docs")
        groups = [(g, i) for g in task["groups"] for i in g["items"] if i["id"] == key]
        check(len(groups) == 1, key)
        g, i = groups[0]
        pair = []
        for pos in (True, False):
            v = edit(uid, docs, source, pos)
            req = dict(
                task=dict(prompt=task["prompt"]),
                group=dict(question=g["question"]),
                item=dict(id=key, text=i["text"]),
                docs=v,
            )
            req_payload = payload(req)
            check(
                list(req_payload)
                == ["question", "submissions", "group", "criterion", "criterion_id"],
                "sender fields",
            )
            check(len(req_payload["submissions"]) == len(docs), "file count")
            for j, x in enumerate(v.values()):
                check(
                    req_payload["submissions"][f"file-{j}"].splitlines()
                    == [f"{j}:{n}|{s}" for n, s in enumerate(x.splitlines(), 1)],
                    "file lines",
                )
            label = "PASS" if pos else "FAIL"
            sid = fp([rid, key, v])[:16]
            meta = verify_visits(v, source, pos) if uid == "B19" else {}
            cases[sid] = dict(
                uid=uid,
                dimension=dimension,
                expected=label,
                run=rid,
                source=original["digest"],
                request=req,
                modified=delta(docs, v),
                user=digest(json.dumps(req_payload, ensure_ascii=False)),
                qa=meta,
            )
            pair.append(sid)
        a, b = [cases[k]["request"]["docs"] for k in pair]
        change = delta(a, b)
        if uid != "B19":
            check(
                change
                == {
                    "B09": {"1": [16]},
                    "B01": {"2": [48]},
                    "B18": {"1": [27]},
                    "B29": {"1": [473]},
                }[uid],
                uid,
            )
        else:
            check(
                144 in change["2"]
                and cases[pair[0]]["qa"]["zero"] == 41
                and cases[pair[1]]["qa"]["zero"] == 20,
                "active rule",
            )
        for key2 in pair:
            cases[key2]["delta"] = change
    check(
        len(cases) == 10 and len({r["user"] for r in cases.values()}) == 10,
        "sample count",
    )
    return cases
