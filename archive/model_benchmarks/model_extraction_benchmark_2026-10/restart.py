"""Stop only this benchmark's server so the launcher can load updated code."""

import argparse
import os
from pathlib import Path
import re
import signal
import subprocess
import time


def process_command(pid):
    result = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "command="],
        capture_output=True, text=True, timeout=5)
    return result.stdout.strip() if result.returncode == 0 else ""


def is_benchmark(command, app_path):
    return bool(re.search(r"(?:^|\s)-m streamlit run " + re.escape(str(app_path)) + r"(?:\s|$)", command))


def listening_pids(port):
    result = subprocess.run(["/usr/sbin/lsof", "-nP", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"],
        capture_output=True, text=True, timeout=5)
    if result.returncode not in {0, 1}:
        raise RuntimeError("Could not inspect the benchmark port. Stop its Terminal window with Control-C first.")
    return sorted({int(pid) for pid in result.stdout.split()})


def process_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def stop_benchmark(app_path, port=8502, grace_seconds=5):
    app_path = Path(app_path).resolve()
    pids = listening_pids(port)
    # Validate every listener before sending any signal. A different service on
    # this port must never be stopped by the benchmark launcher.
    for pid in pids:
        if not is_benchmark(process_command(pid), app_path):
            raise RuntimeError(f"Port {port} belongs to another application (PID {pid}). It was not stopped.")
    for pid in pids:
        print(f"Stopping benchmark process {pid}. Active requests will be interrupted; saved files are retained.", flush=True)
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + grace_seconds
    remaining = list(pids)
    while remaining:
        remaining = [pid for pid in remaining if process_alive(pid)]
        if not remaining or time.monotonic() >= deadline:
            break
        time.sleep(0.2)
    for pid in remaining:
        # Python executor threads can keep the old process alive until all API
        # batches finish. Recheck ownership before completing the restart.
        if is_benchmark(process_command(pid), app_path):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + 3
    while listening_pids(port):
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Port {port} is still busy. The new benchmark was not started.")
        time.sleep(0.2)
    return len(pids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    args = parser.parse_args()
    try:
        stopped = stop_benchmark(args.app)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Could not restart the benchmark: {exc}")
        return 1
    print("Old benchmark stopped. Loading current code." if stopped else "No benchmark server is running. Starting one.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
