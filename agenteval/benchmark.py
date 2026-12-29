"""Pinned JobBench snapshot. The public task and the private rubric never share a payload."""

import functools
import hashlib
import json
import os
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
FILES = Path(os.environ.get("AGENTEVAL_DATASETS", ROOT / "data" / "datasets")).resolve()
MANIFEST = json.loads((ROOT / "datasets/manifest.json").read_text("utf-8"))
LABELS = json.loads((ROOT / "datasets/labels.json").read_text("utf-8"))
BASELINE = json.loads((ROOT / "datasets/baseline.json").read_text("utf-8"))
SPLITS = {
    "easy": ("easy.parquet", "dataset_easy", 63),
    "main": ("tasks.parquet", "dataset", 65),
}


def split_for(key):
    return "main" if key in MANIFEST["main_tasks"] else "easy"


def task_folder(key):
    task_id = MANIFEST["tasks"][key][0]
    return (
        SPLITS[split_for(key)][1]
        + "/"
        + task_id.replace("__task", "/task")
        + "/task_folder/"
    )


URL = (
    "https://huggingface.co/datasets/JobBench/job-bench/resolve/"
    + MANIFEST["revision"]
    + "/"
)


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def verified(name, data):
    if hashlib.sha256(data).hexdigest() != MANIFEST["hashes"][name]:
        raise ValueError(f"{name} 文件校验不一致，请核查数据版本")
    return data


def material(name):
    return verified(name, (FILES / name).read_bytes())


def prepare(source=None):
    FILES.mkdir(exist_ok=True, parents=True)
    for name in MANIFEST["hashes"]:
        target = FILES / name
        if target.exists():
            material(name)
            continue
        subpath = name
        if name not in {entry[0] for entry in SPLITS.values()}:
            (key,) = (k for k, v in MANIFEST["tasks"].items() if name in v[2:])
            subpath = task_folder(key) + name
        if source:
            data = (Path(source) / name).read_bytes()
        else:
            with urlopen(URL + subpath, timeout=55) as resp:
                data = resp.read(50 * 1024**2)
        target.write_bytes(verified(name, data))
    catalog.cache_clear()
    explore.cache_clear()
    return catalog()


@functools.lru_cache(maxsize=3)
def explore(split="easy"):
    filename, _, expected = SPLITS[split]
    import pyarrow as pa
    import pyarrow.parquet as pq

    rows = pq.read_table(
        pa.BufferReader(material(filename)),
        columns=["task_id", "prompt", "reference_files", "rubric_json"],
    ).to_pylist()
    if len({t["task_id"] for t in rows}) != expected or len(rows) != expected:
        raise ValueError(f"{split} 数据与固定版本不符")
    return rows


@functools.lru_cache(maxsize=1)
def catalog():
    tasks = {}
    for k, (task_id, title, *names) in MANIFEST["tasks"].items():
        split = split_for(k)
        row = next(t for t in explore(split) if t["task_id"] == task_id)
        folder = task_folder(k)
        if sorted(row["reference_files"]) != sorted(folder + name for name in names):
            raise ValueError("输入清单与源任务不符")
        for name in names:
            material(name)
        groups = []
        for i, g in enumerate(json.loads(row["rubric_json"])["rubrics"], 1):
            gid = f"{k}{i:02}"
            group = {
                "id": gid,
                "question": g["rubric"],
                "weight": g["weight"],
                "items": [],
            }
            for j, text in enumerate(g["criterion"], 1):
                key = f"{k}.{i:02}.{j:02}"
                label = LABELS[key]
                if label["route"] not in {"Rule", "Judge"} or not text.strip():
                    raise ValueError(key)
                group["items"].append(dict(id=key, text=text, **label))
            groups.append(group)
        check = (
            len(groups),
            sum(g["weight"] for g in groups),
            sum(len(g["items"]) for g in groups),
        )
        if check != tuple(MANIFEST["counts"][k]):
            raise ValueError("评分条件或权重不完整")
        snap = dict(
            task_id=task_id,
            key=k,
            prompt=row["prompt"],
            files=names,
            title=title,
            hashes={f: MANIFEST["hashes"][f] for f in names},
            revision=MANIFEST["revision"],
            split=split,
        )
        tasks[k] = dict(
            snap, groups=groups, input_hash=digest(snap), rubric_hash=digest(groups)
        )
    for key, frozen in BASELINE.items():
        if any(tasks[key][field] != value for field, value in frozen.items()):
            raise ValueError(f"六题回归基线发生变化 · {key}")
    return tasks


def public_task(task):
    return {key: task[key] for key in ("task_id", "prompt", "files")}


def stage(task, cwd):
    cwd.mkdir(parents=True, exist_ok=False)
    for name in task["files"]:
        data = material(name)
        if hashlib.sha256(data).hexdigest() != task["hashes"][name]:
            raise ValueError("材料哈希变化")
        (cwd / name).write_bytes(data)
    for name, ref in task.get("mirrors", {}).items():
        (cwd / name).write_bytes(mirror(name, ref))
    (cwd / "TASK.md").write_text(task["prompt"], encoding="utf-8")


def reference_manifest(task):
    """List optional PDFs without reading them, so a missing file can be shown individually."""
    if task.get("mirrors") or task["split"] != "main":
        return task.get("mirrors", {})
    plan = json.loads((ROOT / "datasets/main_screen.json").read_text("utf8"))
    for candidate in plan["candidates"]:
        if candidate["task_id"] == task["task_id"] and candidate["external"]:
            return candidate["external"]
    return MANIFEST.get("mirrors", {}).get(task["key"], {})


def with_references(task):
    refs = reference_manifest(task)
    if not refs or task.get("mirrors"):
        return task
    for name, ref in refs.items():
        mirror(name, ref)
    return dict(task, mirrors=refs, input_hash=digest([task["input_hash"], refs]))


def mirror(name, ref):
    if Path(name).name != name or not name.endswith(".pdf"):
        raise ValueError("外部材料名称无效")
    body = (ROOT / "data/screen-p1/sources" / name).read_bytes()
    if hashlib.sha256(body).hexdigest() != ref["sha256"]:
        raise ValueError("参考文件发生变化")
    return body
