"""Run the trusted local UI and one independent worker, bound to loopback only."""

import argparse
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from agenteval import benchmark
from agenteval.store import Store


def owns_port(port):
    """Only reuse a running Streamlit instance from this checkout."""
    import psutil

    try:
        for listener in psutil.net_connections(kind="tcp4"):
            if (
                listener.status != "LISTEN"
                or listener.laddr != ("127.0.0.1", port)
                or not listener.pid
            ):
                continue
            proc = psutil.Process(listener.pid)
            args = proc.cmdline()
            return (
                args[1:5] == ["-m", "streamlit", "run", "app.py"]
                and Path(proc.cwd()).resolve() == Path(__file__).resolve().parent
            )
    except (OSError, psutil.Error):
        pass
    return False


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8516)
    p.add_argument("--open", action="store_true")
    p.add_argument(
        "--seed", action="store_true", help="create one labelled offline example"
    )
    args = p.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    db = Store()
    url = f"http://127.0.0.1:{args.port}"
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", args.port))
    except OSError:
        if args.open and owns_port(args.port):
            webbrowser.open(url)
            return
        p.error(f"端口 {args.port} 不可用，请改用 --port 指定其他端口")
    benchmark.prepare()
    if args.seed and not db.experiments():
        db.submit(
            "完整示例 · 银行对账与拨款分析",
            ["B", "G"],
            ["codex", "dsh"],
            token="seed-v2",
            mode="demo",
        )
    print("AgentEval", url, flush=True)
    children = []
    try:
        if not db.many(
            "select * from health where id='worker' and created>?", time.time() - 16
        ):
            children.append(
                subprocess.Popen([sys.executable, "-m", "agenteval.worker"])
            )
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "streamlit",
                    "run",
                    "app.py",
                    "--server.address",
                    "127.0.0.1",
                    "--server.port",
                    str(args.port),
                    "--server.headless=true",
                ]
            )
        )
        if args.open:
            time.sleep(2)
            webbrowser.open(url)
        while all(c.poll() is None for c in children):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                child.wait(10)
        if len(children) == 2:
            with db.tx() as conn:
                conn.execute(
                    "delete from health where id='worker' and body=?",
                    (str(children[0].pid),),
                )


if __name__ == "__main__":
    main()
