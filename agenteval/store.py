"""Single-user transactional experiment log. Every attempt and assessment has a new ID."""

import json
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from . import benchmark as bench, artifacts, scoring, judge
from .runtime import CODEX_DEFAULT, CODEX_EFFORT


def uid():
    return uuid.uuid4().hex


def js(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=False)


def score_stamp(r, cfg):
    task = json.loads(r["snapshot"])
    return bench.digest(
        [task["rubric_hash"], scoring.VERSION, cfg, r["mode"] == "demo"]
    )


def home():
    return Path(
        os.environ.get("AGENTEVAL_HOME", bench.ROOT / "data" / "local")
    ).resolve()


def config():
    d = bench.ROOT / ".local" / "settings.json"
    if d.is_file():
        for key, value in json.loads(d.read_text("utf-8-sig")).items():
            if key.startswith("AGENTEVAL_") and isinstance(value, str):
                os.environ.setdefault(key, value)


def model_list():
    return [CODEX_DEFAULT] + [
        v.strip()
        for v in os.environ.get("AGENTEVAL_CODEX_MODELS", "").split(",")
        if v.strip() and not v.strip().startswith("-") and v.strip() != CODEX_DEFAULT
    ]


class Store:
    def __init__(self, root=None):
        config()
        self.root = Path(root or home()).resolve()
        self.root.mkdir(exist_ok=True, parents=True)
        self.path = self.root / "eval.sqlite3"
        for attempt in range(8):
            try:
                with self.tx() as db:
                    db.execute("pragma journal_mode=WAL")
                    db.executescript(
                        Path(__file__).with_name("schema.sql").read_text("utf-8")
                    )
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc) or attempt == 7:
                    raise
                time.sleep(0.05 * (attempt + 1))

    @contextmanager
    def tx(self, lock=False):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                if lock:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def many(self, sql, *args):
        with self.tx() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def one(self, sql, *args):
        rows = self.many(sql, *args)
        if not rows:
            raise ValueError("记录不存在或已删除")
        return rows[0]

    def experiments(self):
        return self.many("select * from experiment order by created desc")

    def exp(self, eid):
        return self.one("select * from experiment where id=?", eid)

    def runs(self, eid):
        return self.many("select * from run where exp=? order by rowid", eid)

    def run(self, rid):
        return self.one("select * from run where id=?", rid)

    def task(self, rid):
        return json.loads(
            self.one("select snapshot from run where id=?", rid)["snapshot"]
        )

    def submit(
        self,
        name,
        keys,
        agents,
        token,
        mode="live",
        timeout=900,
        models=None,
        engine="local",
        versions=None,
        import_agent=None,
        mirrors=False,
    ):
        if not name.strip() or not token or not 20 <= timeout <= 7200:
            raise ValueError("实验名、时限或提交令牌有误")
        tasks = bench.catalog()
        if mirrors:
            tasks = {
                k: bench.with_references(v) if k in keys else v
                for k, v in tasks.items()
            }
        if (
            mode not in {"demo", "live", "import", "mixed"}
            or not keys
            or not agents
            or engine not in {"local", *judge.ENGINES}
        ):
            raise ValueError("请选择题目和候选")
        if (
            len(set(keys)) != len(keys)
            or len(set(agents)) != len(agents)
            or set(agents) - {"codex", "dsh"}
            or set(keys) - tasks.keys()
        ):
            raise ValueError("无效或重复题目、候选")
        if len({tasks[k]["split"] for k in keys}) != 1:
            raise ValueError("Easy 和 Main 必须分开创建实验")
        if mode == "mixed" and (len(agents) != 2 or import_agent not in agents):
            raise ValueError("混合实验必须选择两端并指定一侧导入")
        models = dict(models or {})
        live_codex = "codex" in agents and (
            mode == "live" or (mode == "mixed" and import_agent != "codex")
        )
        if live_codex:
            models.setdefault("codex", CODEX_DEFAULT)
        if any(
            v and (k != "codex" or v not in model_list()) for k, v in models.items()
        ):
            raise ValueError("未知模型")
        if engine in judge.ENGINES and (not judge.config()["ready"] or mode == "demo"):
            raise ValueError("请先配置 Judge")
        exp = uid()
        cfg = dict(
            timeout=timeout,
            versions=versions or {},
            models=models,
            engine=engine,
            policy="local-unverified",
            sandbox="mxc"
            if os.environ.get("AGENTEVAL_CODEX_MXC") == "1"
            else "profile",
            judge=judge.settings(engine) or None,
        )
        if live_codex and models["codex"] == CODEX_DEFAULT:
            cfg["codex_reasoning_effort"] = CODEX_EFFORT
        with self.tx(True) as db:
            old = db.execute(
                "select id from experiment where token=?", (token,)
            ).fetchone()
            if old:
                return old[0]
            db.execute(
                "insert into experiment values(?,?,?,?,?,?)",
                (exp, token, name.strip()[:120], mode, time.time(), js(cfg)),
            )
            for k in keys:
                for a in agents:
                    origin = (
                        ("import" if a == import_agent else "live")
                        if mode == "mixed"
                        else mode
                    )
                    db.execute(
                        """insert into run(id,exp,task,agent,mode,model,snapshot,state,timeout,engine)
                    values(?,?,?,?,?,?,?,?,?,?)""",
                        (
                            uid(),
                            exp,
                            k,
                            a,
                            origin,
                            models.get(a, ""),
                            js(tasks[k]),
                            "awaiting" if origin == "import" else "queued",
                            timeout,
                            engine,
                        ),
                    )
        return exp

    def claim(self):
        with self.tx(True) as db:
            now = time.time()
            if db.execute(
                "select 1 from run where state='running' and heartbeat>?", (now - 30,)
            ).fetchone():
                # Keep live agents serial. Independent callers may claim demo rows for offline tests.
                allowed = "and mode='demo'"
            else:
                allowed = ""
            row = db.execute(
                f"""update run set state='running',started=?,heartbeat=?,owner=?
                where rowid=(select rowid from run where state='queued' {allowed} order by rowid limit 1)
                returning *""",
                (now, now, os.getpid()),
            ).fetchone()
            return dict(row) if row else None

    def pulse(self, rid):
        with self.tx(True) as db:
            row = db.execute(
                "update run set heartbeat=? where id=? and state='running' returning cancel",
                (time.time(), rid),
            ).fetchone()
            return not row or bool(row[0])

    def cancel(self, rid):
        with self.tx(True) as db:
            db.execute(
                """update run set cancel=1,state=case when state='running' then state else 'cancelled' end
                where id=? and state in ('queued','running','awaiting')""",
                (rid,),
            )

    def retry(self, rid):
        new = uid()
        with self.tx(True) as db:
            r = db.execute("select * from run where id=?", (rid,)).fetchone()
            if not r or r["state"] in {"queued", "running", "awaiting"}:
                raise ValueError("任务仍在执行")
            pending = db.execute(
                "select max(attempt),sum(state in ('queued','running','awaiting')) from run where exp=? and agent=? and task=?",
                (r["exp"], r["agent"], r["task"]),
            ).fetchone()
            if pending[1]:
                raise ValueError("已经有重试在队列中")
            model = r["model"]
            if r["mode"] == "live" and r["agent"] == "codex" and not model:
                model = CODEX_DEFAULT
            db.execute(
                """insert into run(id,exp,task,agent,mode,model,snapshot,state,timeout,engine,attempt,parent)
                select ?,exp,task,agent,mode,?,snapshot,?,timeout,engine,?,id from run where id=?""",
                (
                    new,
                    model,
                    "awaiting" if r["mode"] == "import" else "queued",
                    pending[0] + 1,
                    rid,
                ),
            )
        return new

    def events(self, rid):
        return self.many("select * from event where run=? order by id", rid)

    def emit(self, rid, event, source="live", seq=None):
        with self.tx(True) as db:
            if seq is None:
                seq = db.execute(
                    "select count(*) from event where run=? and source=?", (rid, source)
                ).fetchone()[0]
            db.execute(
                """insert or ignore into event(run,source,seq,kind,summary,call_id,truncated,created)
              values(?,?,?,?,?,?,?,?)""",
                (
                    rid,
                    source,
                    seq,
                    event["kind"],
                    event["summary"][:4000],
                    event.get("call_id", ""),
                    bool(event.get("truncated")),
                    time.time(),
                ),
            )

    def history(self, rid):
        from . import history

        r = self.run(rid)
        if not r["session_id"] or r["mode"] != "live":
            raise ValueError("没有可核实的运行会话")
        cwd = self.workspace(rid)
        path = history.find_history(r["agent"], r["session_id"], cwd)
        events = history.read_history(r["agent"], path, r["session_id"], cwd)
        for i, event in enumerate(events):
            self.emit(rid, event, "history", i)
        if events:
            with self.tx() as db:
                db.execute("update run set trace_status='ready' where id=?", (rid,))
        return len(events)

    def workspace(self, rid):
        if len(rid) != 32 or not rid.isalnum():
            raise ValueError("无效 ID")
        return self.root / "jobs" / rid / "workspace"

    def receipt(self, rid, sid=None):
        receipts = self.many(
            """select p.* from supplement p join assessment a on p.first_score=a.id
              where p.run=? and (? is null or a.rowid <=
              (select rowid from assessment where id=? and run=p.run))""",
            rid,
            sid,
            sid,
        )
        if not receipts:
            return None
        row = receipts[0]
        data = json.loads(row["payload"])
        if bench.digest([rid, row["first_score"], data]) != row["checksum"]:
            raise ValueError("补收材料校验失败")
        return data

    def unreadable(self, rid, sid=None):
        missing = json.loads(self.run(rid)["warnings"])
        return bool(missing) and set(missing) != set(self.receipt(rid, sid) or {})

    def docs(self, rid, sid=None):
        r = self.run(rid)
        if not r["checksum"]:
            return {}
        docs = artifacts.thaw(self.root / "archive" / rid, r["checksum"])
        for name, row in (self.receipt(rid, sid) or {}).items():
            if row["method"] == "excluded-build":
                continue
            if name in docs:
                raise ValueError("补收文件重名")
            docs[name] = row["text"]
        return docs

    def ingest(self, rid, docs):
        r = self.run(rid)
        if not docs or r["state"] != "awaiting":
            raise ValueError("未找到等待导入的任务")
        for name in docs:
            artifacts.safe_name(name)
            if Path(name).suffix.lower() not in artifacts.SUFFIXES:
                raise ValueError("仅接收文本交付")
        self.finish(r, dict(state="succeeded", trace_status="off"), docs, [])

    def finish(self, r, out, docs, warnings):
        rid = r["id"]
        state = out["state"]
        if state not in (
            "succeeded",
            "failed",
            "timed_out",
            "cancelled",
            "interrupted",
        ):
            raise ValueError("无效终态")
        sha = artifacts.freeze(self.root / "archive", rid, docs) if docs else ""
        with self.tx(True) as db:
            row = db.execute(
                "select state,cancel from run where id=?", (rid,)
            ).fetchone()
            if not row or row[0] not in ("running", "awaiting"):
                return
            if row[1]:
                state = "cancelled"
            session = out.get("session_id", "")
            trace = out.get("trace_status", "missing")
            if (
                session
                and db.execute(
                    "select 1 from run where agent=? and session_id=? and id!=?",
                    (r["agent"], session, rid),
                ).fetchone()
            ):
                trace = "ambiguous"
            if trace == "ambiguous":
                db.execute("delete from event where run=?", (rid,))
                session = ""
            db.execute(
                """update run set state=?,ended=?,error=?,trace_status=?,session_id=?,usage=?,
                checksum=?,warnings=? where id=?""",
                (
                    state,
                    time.time(),
                    out.get("error", "")[:500],
                    trace,
                    session,
                    js(out.get("usage") or {}),
                    sha,
                    js(warnings),
                    rid,
                ),
            )
            if state == "succeeded":
                submitted = json.loads(
                    db.execute(
                        "select config from experiment where id=?", (r["exp"],)
                    ).fetchone()[0]
                )
                self._queue(
                    db, r, r["engine"], initial_config=submitted.get("judge") or {}
                )

    def _queue(self, db, r, engine, base=None, initial_config=None):
        if engine not in {"local", *judge.ENGINES}:
            raise ValueError("未知评分器")
        sid = uid()
        cfg = judge.settings(engine)
        if initial_config is not None:
            cfg = initial_config
        stamp = score_stamp(r, cfg)
        db.execute(
            """insert into assessment(id,run,engine,state,created,fingerprint,config,base)
            values(?,?,?,'pending',?,?,?,?)""",
            (sid, r["id"], engine, time.time(), stamp, js(cfg), base),
        )
        return sid

    def regrade(self, rid, engine, only_errors=False, source=None):
        r = self.run(rid)
        if r["state"] != "succeeded" or (
            engine in judge.ENGINES
            and (not judge.config()["ready"] or r["mode"] == "demo")
        ):
            raise ValueError("本次运行不可用该评分模式")
        with self.tx(True) as db:
            row = db.execute(
                "select * from assessment where run=? order by rowid desc limit 1",
                (rid,),
            ).fetchone()
            if row and row["state"] in {"pending", "scoring"}:
                raise ValueError("已有评分任务")
            if only_errors:
                if not source:
                    raise ValueError("选择要重试的原评分版本")
                row = db.execute(
                    "select * from assessment where id=? and run=?", (source, rid)
                ).fetchone()
                if not row or row["state"] not in ("finished", "error"):
                    raise ValueError("评分版本无效")
                old = self.sheet(rid, source)
                if len(old["items"]) == old["summary"]["n"] and all(
                    x["decision"] != "ERROR" for x in old["items"].values()
                ):
                    raise ValueError("没有异常或缺失的判定")
            if only_errors and (
                not row
                or row["engine"] != engine
                or row["config"] != js(judge.settings(engine))
                or row["fingerprint"] != score_stamp(r, json.loads(row["config"]))
            ):
                raise ValueError("规则或评分配置有变，请完整重评")
            return self._queue(db, r, engine, row["id"] if only_errors else None)

    def finalize(self, sources, corrections=()):
        """Create automatic versions from latest frozen Judge runs in one transaction.

        sources maps run ID to expected assessment ID. No new model calls.
        corrections are explicit, version-bound human decisions, never generated labels.
        """
        if not sources:
            raise ValueError("没有可转换的版本")
        out = {}
        with self.tx(True) as db:
            for rid, source in sources.items():
                r = self.run(rid)
                s = self.sheet(rid)
                if (
                    not s
                    or s["id"] != source
                    or s["engine"] != "judge"
                    or s["state"] != "finished"
                    or r["state"] != "succeeded"
                    or r["mode"] == "demo"
                    or self.unreadable(rid, source)
                    or set(s["items"]) != set(scoring.criteria(self.task(rid)))
                ):
                    raise ValueError("需要最新完整的真实 Judge 版本")
                cfg = json.loads(s["config"])
                if s["fingerprint"] != score_stamp(r, cfg):
                    raise ValueError("评分配置或规则不匹配")
                docs = self.docs(rid)
                sid = self._queue(
                    db,
                    r,
                    "auto",
                    base=source,
                    initial_config=dict(cfg, policy=judge.AUTO_POLICY),
                )
                out[rid] = sid
                for key, body in db.execute(
                    "select key,body from decision where score=?", (source,)
                ):
                    value = judge.automatic(json.loads(body), docs)
                    db.execute(
                        "insert into decision values(?,?,?)", (sid, key, js(value))
                    )
                db.execute(
                    "insert into review select ?,key,revision,decision,reason,evidence,author,created from review where score=?",
                    (sid, source),
                )
                db.execute(
                    "insert into note select ?,key,event_ids,body,status,author,created from note where score=?",
                    (sid, source),
                )
                now = time.time()
                db.execute(
                    "update assessment set state='finished',started=?,ended=? where id=?",
                    (now, now, sid),
                )
            for c in corrections:
                if (
                    sources.get(c["run"]) != c["score"]
                    or c["decision"] not in {"PASS", "FAIL", "REVIEW"}
                    or not all(c[f].strip() for f in ("author", "reason", "evidence"))
                ):
                    raise ValueError("复核版本或内容无效")
                sid = out[c["run"]]
                current = db.execute(
                    "select count(*) from review where score=? and key=?",
                    (sid, c["key"]),
                ).fetchone()[0]
                if current != c["rev"]:
                    raise ValueError("复核记录已更新")
                db.execute(
                    "insert into review values(?,?,?,?,?,?,?,?)",
                    (
                        sid,
                        c["key"],
                        current + 1,
                        c["decision"],
                        c["reason"],
                        c["evidence"],
                        c["author"],
                        time.time(),
                    ),
                )
        return out

    def versions(self, rid):
        return self.many(
            "select * from assessment where run=? order by rowid desc", rid
        )

    def claim_score(self):
        with self.tx(True) as db:
            row = db.execute(
                """update assessment set state='scoring',started=?,owner=? where rowid=
              (select rowid from assessment where state='pending' order by rowid limit 1) returning *""",
                (time.time(), os.getpid()),
            ).fetchone()
            return dict(row) if row else None

    def save_item(self, sid, key, item):
        with self.tx() as db:
            db.execute("insert into decision values(?,?,?)", (sid, key, js(item)))

    def inherit(self, sid, source, key):
        """Copy the machine decision and its append-only review chain together."""
        with self.tx(True) as db:
            db.execute(
                "insert into decision select ?,key,body from decision where score=? and key=?",
                (sid, source, key),
            )
            db.execute(
                """insert into review select ?,key,revision,decision,reason,evidence,author,created
                from review where score=? and key=?""",
                (sid, source, key),
            )

    def complete(self, sid, error=""):
        with self.tx(True) as db:
            db.execute(
                "update assessment set state=?,ended=?,error=? where id=?",
                ("error" if error else "finished", time.time(), error[:500], sid),
            )

    def sheet(self, rid, sid=None):
        rows = self.versions(rid)
        a = next((v for v in rows if sid is None or sid == v["id"]), None)
        if not a:
            return None
        task = self.task(rid)
        items = {
            row["key"]: dict(json.loads(row["body"]), rev=0)
            for row in self.many("select * from decision where score=?", a["id"])
        }
        revs = self.many("select * from review where score=? order by rowid", a["id"])
        for rev in revs:
            items[rev["key"]].update(
                decision=rev["decision"], rev=rev["revision"], review=rev
            )
        info = scoring.summary(task, {k: v["decision"] for k, v in items.items()})
        if a["state"] != "finished":
            info["score"] = None
        return dict(a, items=items, summary=info, reviews=revs)

    def review(self, sid, key, decision, reason, evidence, revision, author="local"):
        if decision not in {"PASS", "FAIL", "REVIEW"} or not all(
            v.strip() for v in [reason, evidence, author]
        ):
            raise ValueError("填写复核人、依据和理由")
        with self.tx(True) as db:
            if not db.execute(
                """select 1 from decision d join assessment a on d.score=a.id
             where d.score=? and d.key=? and a.state='finished'""",
                (sid, key),
            ).fetchone():
                raise ValueError("该版本尚未完成")
            count = db.execute(
                "select count(*) from review where score=? and key=?", (sid, key)
            ).fetchone()[0]
            if count != revision:
                raise ValueError("结论已更新，请刷新")
            db.execute(
                "insert into review values(?,?,?,?,?,?,?,?)",
                (
                    sid,
                    key,
                    revision + 1,
                    decision,
                    reason,
                    evidence,
                    author,
                    time.time(),
                ),
            )

    def notes(self, sid):
        return self.many("select * from note where score=? order by rowid desc", sid)

    def note(self, sid, key, ids, body, status, author="local"):
        if (
            not body.strip()
            or not author.strip()
            or status not in {"uncertain", "confirmed"}
        ):
            raise ValueError("需填写人工依据和记录人")
        if not self.many("select 1 from decision where score=? and key=?", sid, key):
            raise ValueError("未找到评分项")
        rid = self.one("select run from assessment where id=?", sid)["run"]
        if set(ids) - {v["id"] for v in self.events(rid)}:
            raise ValueError("不能关联其它运行事件")
        with self.tx() as db:
            db.execute(
                "insert into note values(?,?,?,?,?,?,?)",
                (sid, key, js(ids), body, status, author, time.time()),
            )

    def recover(self):
        import psutil

        def alive(row):
            try:
                return psutil.Process(row["owner"]).create_time() <= row["started"] + 1
            except psutil.NoSuchProcess:
                return False
            except (psutil.AccessDenied, TypeError):
                return True

        with self.tx(True) as db:
            for r in db.execute(
                "select * from run where state='running' and heartbeat<?",
                (time.time() - 30,),
            ):
                if not alive(r):
                    db.execute(
                        "update run set state='interrupted',error='Worker 中断，请检查后手动重试',ended=? where id=?",
                        (time.time(), r["id"]),
                    )
            for a in db.execute("select * from assessment where state='scoring'"):
                if not alive(a):
                    db.execute(
                        "update assessment set state='error',error='评分中断，请手动恢复' where id=?",
                        (a["id"],),
                    )

    def delete(self, eid):
        with self.tx(True) as db:
            runs = db.execute("select * from run where exp=?", (eid,)).fetchall()
            if (
                any(r["state"] in ("queued", "running") for r in runs)
                or db.execute(
                    "select 1 from assessment a join run r on a.run=r.id where r.exp=? and a.state in ('scoring','pending')",
                    (eid,),
                ).fetchone()
            ):
                raise ValueError("实验尚未结束")
            db.execute("delete from experiment where id=?", (eid,))
        for r in runs:
            for folder in ("jobs", "archive"):
                root = self.root / folder
                path = root / r["id"]
                if (
                    path.exists()
                    and path.resolve() == path
                    and path.parent == root
                    and len(r["id"]) == 32
                ):
                    shutil.rmtree(path)
