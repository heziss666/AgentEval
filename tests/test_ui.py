from streamlit.testing.v1 import AppTest


def test_open_existing_only_for_same_workspace(tmp_path, monkeypatch):
    import launch
    import psutil
    from pathlib import Path
    from types import SimpleNamespace

    root = Path(launch.__file__).resolve().parent
    proc = SimpleNamespace(
        cmdline=lambda: [
            "python",
            "-m",
            "streamlit",
            "run",
            "app.py",
            "--server.address",
            "127.0.0.1",
            "--server.port",
            "8516",
        ],
        cwd=lambda: str(root),
    )
    monkeypatch.setattr(psutil, "Process", lambda pid: proc)
    monkeypatch.setattr(
        psutil,
        "net_connections",
        lambda kind: [
            SimpleNamespace(pid=32, laddr=("127.0.0.1", 8516), status="LISTEN")
        ],
    )
    assert launch.owns_port(8516)
    assert not launch.owns_port(8517)
    proc.cwd = lambda: str(tmp_path)
    assert not launch.owns_port(8516)


def test_starts_and_creates_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTEVAL_HOME", str(tmp_path))
    app = AppTest.from_file("app.py", default_timeout=25).run()
    assert not app.exception
    button = next(b for b in app.button if b.label == "运行离线示例")
    button.click().run()
    assert not app.exception
    from agenteval.store import Store

    assert len(Store(tmp_path).experiments()) == 1
