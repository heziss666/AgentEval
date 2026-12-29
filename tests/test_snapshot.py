"""The public snapshot must work without the local run archive or site packages."""

import json
import subprocess
import sys

import pytest

from scripts import check_snapshot as snapshot


def test_public_snapshot_without_site_packages():
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-X", "utf8", "-m", "scripts.check_snapshot"],
        cwd=snapshot.ROOT,
        check=True,
        capture_output=True,
        encoding="utf8",
    )
    assert "813 条有效判词" in result.stdout
    assert "269 / 185 / 122" in result.stdout
    assert "82 / 58 / 42" in result.stdout


def test_no_private_dependency_or_implicit_export(monkeypatch):
    monkeypatch.setattr(snapshot, "ARCHIVE", snapshot.ROOT / "absent-test-archive")
    monkeypatch.setattr(sys, "argv", ["check_snapshot"])
    before = snapshot.SNAPSHOT.read_bytes()
    snapshot.main()
    sys.argv.append("--export")
    with pytest.raises(SystemExit, match="2"):
        snapshot.main()
    assert snapshot.SNAPSHOT.read_bytes() == before


def test_snapshot_rejects_duplicate_and_invalid_denominators():
    rows = snapshot.load()
    assert len(rows) == 17 * 3 * 2
    for changed in (
        rows[1],
        rows[0]._replace(valid=0),
        rows[0]._replace(first_valid=1),
        rows[0]._replace(supported=0),
    ):
        with pytest.raises(ValueError):
            snapshot.check([changed, *rows[1:]])


def test_snapshot_matches_archive_when_present():
    if not snapshot.ARCHIVE.is_file():
        pytest.skip("未提供本机合并归档")
    data = json.loads(snapshot.ARCHIVE.read_text("utf-8-sig"))
    assert snapshot.aggregate(data) == snapshot.load()
