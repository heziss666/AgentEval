"""A supervised process tree with a bounded, incremental stdout reader."""

import os
import signal
import subprocess
import threading
import time
from contextlib import ExitStack, contextmanager


@contextmanager
def _tree(args, cwd, env, pipes):
    options = dict(
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        shell=False,
    )
    if os.name != "nt":
        proc = pipes.enter_context(
            subprocess.Popen(args, start_new_session=True, **options)
        )
        try:
            yield proc
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return

    import psutil
    import win32api
    import win32con
    import win32job
    import win32process

    # Suspend before any CLI code can run. Never let an unassigned process
    # create children, even for a short-lived version/help invocation.
    job = win32job.CreateJobObject(None, "")
    proc = None
    try:
        info = win32job.JobObjectExtendedLimitInformation
        limits = win32job.QueryInformationJobObject(job, info)
        limits["BasicLimitInformation"]["LimitFlags"] |= (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        win32job.SetInformationJobObject(job, info, limits)
        flags = subprocess.CREATE_NO_WINDOW | win32con.CREATE_SUSPENDED
        proc = pipes.enter_context(
            subprocess.Popen(args, creationflags=flags, **options)
        )
        rights = win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE
        handle = win32api.OpenProcess(rights, False, proc.pid)
        try:
            win32job.AssignProcessToJobObject(job, handle)
        finally:
            handle.Close()
        (main,) = psutil.Process(proc.pid).threads()
        thread = win32api.OpenThread(win32con.THREAD_SUSPEND_RESUME, False, main.id)
        try:
            win32process.ResumeThread(thread)
        finally:
            thread.Close()
        yield proc
    finally:
        job.Close()
        if proc is not None and proc.poll() is None:
            proc.kill()  # covers failure to bind the suspended process


def run(args, cwd, env, stdin, timeout, cancelled, accept):
    """Return (exit code, stop reason). Never retain stderr or the full stdout."""
    stop = ""
    broken = threading.Event()
    deadline = time.monotonic() + timeout
    # Exit in this order: terminate descendants (closing inherited handles),
    # finish draining buffered terminal events, then close the parent's pipes.
    with ExitStack() as pipes, _tree(args, cwd, env, pipes) as proc:

        def send():
            try:
                with proc.stdin:
                    proc.stdin.write(stdin)
            except (OSError, ValueError):
                broken.set()

        def read():
            try:
                limit = 4 * 1024**2
                remaining = 64 * 1024**2
                while line := proc.stdout.readline(limit + 1):
                    remaining -= len(line)
                    if remaining < 0 or len(line) > limit:
                        broken.set()
                        return
                    accept(line)
            except Exception:
                broken.set()

        writer = threading.Thread(target=send, daemon=True)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        writer.start()
        pipes.callback(reader.join, 5)
        pipes.callback(writer.join, 1)
        while proc.poll() is None:
            if cancelled():
                stop = "cancelled"
            elif time.monotonic() >= deadline:
                stop = "timed_out"
            elif broken.wait(0.05):
                stop = "interrupted"
            if stop:
                break
    if broken.is_set() or reader.is_alive() or writer.is_alive():
        stop = stop or "interrupted"
    return proc.returncode, stop
