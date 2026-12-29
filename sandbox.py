"""Run untrusted Python code on one stdin input, with limits (macOS).

Each run is a fresh subprocess in its own process group, under a per-run macOS
`sandbox-exec` profile:
- no network, no signals, no app-preference reads or writes, no opening apps or URLs,
  no clipboard, no Apple Events, no shared memory, and no running any program but Python;
- no writes anywhere except the run's own temporary folder (and /dev/null);
- no reading file contents under /Users, /private/tmp, /private/var/folders or
  /Volumes, except the run's own folder, the Python install and this project's .venv
  (so numpy works). That blocks the repo, the .env file, ~/.ssh and other runs.
stdin, stdout and stderr are unlinked temporary files that the child gets only as file
descriptors. It has no path to them, so it can't swap one for a symlink or a FIFO and trick
the parent (review round 3, BF-2/3/4). Also: an empty environment, a CPU-time limit, no
forking, a per-file size limit, Python's 4,300-digit integer limit lifted, a wall-clock
timeout, a memory watchdog, and output and disk caps. Each kills the whole process group.

Known residual risk: child code can read the *launch environment* of your other processes,
through a sysctl that no sandbox rule here blocks. It has no network and can't write outside
its folder, so it can't send anything out. Still, never export secrets in your shell, and
launch pipeline scripts with a scrubbed environment (`env -i`).
"""
import os
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass

import psutil

TIMEOUT_S = 6.0
MEM_LIMIT_MB = 512
OUTPUT_LIMIT_MB = 32       # stdout + stderr
DISK_LIMIT_MB = 64         # everything the program writes in its own folder
POLL_S = 0.05
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
CHILD_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "en_US.UTF-8", "PYTHONIOENCODING": "utf-8"}

_WRAPPER = (
    "import resource, runpy, sys\n"
    "sys.set_int_max_str_digits(0)\n"
    "resource.setrlimit(resource.RLIMIT_CPU, ({cpu}, {cpu}))\n"
    "resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))\n"
    "resource.setrlimit(resource.RLIMIT_FSIZE, ({fsize}, {fsize}))\n"
    # At most 64 open files, so deleted-but-open files can't dodge the disk cap (review S3).
    "resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))\n"
    "sys.argv = ['solution.py']\n"
    "runpy.run_path('solution.py', run_name='__main__')\n"
)


def true_case(path):
    """Real path with the exact on-disk letter case (the sandbox matches paths exactly)."""
    path, cur = os.path.realpath(path), "/"
    for part in path.split(os.sep)[1:]:
        try:
            match = next((e for e in os.listdir(cur) if e.lower() == part.lower()), part)
        except OSError:
            match = part
        cur = os.path.join(cur, match)
    return cur


PYTHON = sys.executable   # the project venv's interpreter (has numpy)
PYTHON_REAL = true_case(os.path.realpath(sys.executable))
PYTHON_LINK = true_case(sys.executable)
PY_ROOT = true_case(os.path.dirname(os.path.dirname(os.path.realpath(sys._base_executable))))
VENV_ROOT = true_case(sys.prefix)


def _profile(run_dir):
    return (
        "(version 1)(allow default)"
        "(deny network*)(deny signal)(deny lsopen)"
        # No running other programs (e.g. osascript), no Apple Events, no shared memory
        # that outlives the run (review round 4, S1/S2). Only the Python binary may be exec'd.
        "(deny appleevent-send)(deny ipc-posix*)(deny ipc-sysv*)"
        f'(deny process-exec)(allow process-exec (literal "{PYTHON_REAL}") (literal "{PYTHON_LINK}"))'
        "(deny user-preference-read)(deny user-preference-write)"
        '(deny mach-lookup (global-name "com.apple.pasteboard.1"))'
        "(deny file-write*)"
        f'(allow file-write* (subpath "{run_dir}") (literal "/dev/null"))'
        '(deny file-read-data (subpath "/Users") (subpath "/private/tmp")'
        ' (subpath "/private/var/folders") (subpath "/Volumes"))'
        f'(allow file-read-data (subpath "{run_dir}") (subpath "{PY_ROOT}") (subpath "{VENV_ROOT}"))'
    )


@dataclass
class RunResult:
    status: str   # "ok" | "error" | "timeout" | "memory" | "output_limit" | "disk_limit"
    stdout: str
    stderr: str
    seconds: float


def _rss_mb(pid):
    try:
        parent = psutil.Process(pid)
        procs = [parent] + parent.children(recursive=True)
        return sum(p.memory_info().rss for p in procs) / 1e6
    except psutil.Error:
        return 0.0


def _dir_bytes(path, stop_at):
    total = 0
    for root, dirs, files in os.walk(path):          # doesn't follow symlinks
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
            if total > stop_at:
                return total
    return total


def _kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def run_code(code: str, stdin: str, timeout_s: float = TIMEOUT_S) -> RunResult:
    if not os.path.exists(SANDBOX_EXEC):
        raise RuntimeError("sandbox-exec not found; refusing to run untrusted code.")
    out_limit, disk_limit = OUTPUT_LIMIT_MB * 1_000_000, DISK_LIMIT_MB * 1_000_000
    with tempfile.TemporaryDirectory() as tmp, \
            tempfile.TemporaryFile() as in_f, tempfile.TemporaryFile() as out_f, \
            tempfile.TemporaryFile() as err_f:
        run_dir = true_case(tmp)
        with open(os.path.join(run_dir, "solution.py"), "w") as f:
            f.write(code)
        in_f.write(stdin.encode("utf-8"))
        in_f.seek(0)
        wrapper = _WRAPPER.format(cpu=int(timeout_s) + 1, fsize=out_limit)
        status, proc, start = None, None, time.monotonic()
        try:
            proc = subprocess.Popen(
                [SANDBOX_EXEC, "-p", _profile(run_dir), PYTHON, "-I", "-B", "-c", wrapper],
                stdin=in_f, stdout=out_f, stderr=err_f,
                cwd=run_dir, env=CHILD_ENV, start_new_session=True,
            )
            while True:
                try:
                    proc.wait(timeout=POLL_S)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() - start > timeout_s:
                        status = "timeout"
                    elif _rss_mb(proc.pid) > MEM_LIMIT_MB:
                        status = "memory"
                    elif os.fstat(out_f.fileno()).st_size + os.fstat(err_f.fileno()).st_size > out_limit:
                        status = "output_limit"
                    elif _dir_bytes(run_dir, disk_limit) > disk_limit:
                        status = "disk_limit"
                    if status:
                        break
        finally:
            if proc is not None:
                _kill_group(proc)
                proc.wait()
        seconds = time.monotonic() - start
        out_size = os.fstat(out_f.fileno()).st_size
        out_f.seek(0)
        err_f.seek(0)
        stdout = out_f.read(out_limit).decode("utf-8", errors="replace")
        stderr = err_f.read(64_000).decode("utf-8", errors="replace")
        if status is None and out_size >= out_limit:
            status = "output_limit"        # hit the per-file size limit
        if status is None:
            if proc.returncode == 0:
                status = "ok"
            elif proc.returncode == -signal.SIGXCPU:
                status = "timeout"
            else:
                status = "error"
        return RunResult(status, stdout, stderr, seconds)


def _canary():
    """Fail loudly at import if the sandbox itself is broken, instead of every run
    quietly reporting 'error'."""
    r = run_code("print(int(input()) + 1)\n", "41\n")
    if r.status != "ok" or r.stdout.strip() != "42":
        raise RuntimeError(f"Sandbox canary failed: {r.status} {r.stderr[:300]}")
    # ...and that it is isolated, not just runnable (review round 4, S4).
    probe = os.path.join(tempfile.gettempdir(), "sandbox_canary_probe")
    r = run_code(f"open({probe!r}, 'w').write('x')\n", "")
    if r.status == "ok" or os.path.exists(probe):
        raise RuntimeError("Sandbox canary: a write outside the run folder was NOT blocked.")


_canary()
