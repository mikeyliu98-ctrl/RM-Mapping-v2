#!/bin/zsh
# Double-click in Finder to launch the standalone benchmark with its own Python.

benchmark_directory=${0:A:h}
project_directory=${benchmark_directory:h}
python_executable="$project_directory/.venv/bin/python"
benchmark_url="http://localhost:8502"

launch_error() {
    print -u2 -- "\nCould not launch the benchmark: $1"
    if [[ -t 0 ]]; then
        read "?Press Return to close this window. "
    fi
    exit 1
}

[[ -x "$python_executable" ]] || launch_error "The project's Python environment is missing at $python_executable."
[[ -f "$benchmark_directory/app.py" ]] || launch_error "The benchmark app.py file is missing."
cd "$project_directory" || launch_error "The project folder cannot be opened."

"$python_executable" -c 'import streamlit' >/dev/null 2>&1 || launch_error "Streamlit is not installed in the project's Python environment."

# A small diagnostic option lets setup be checked without starting a server.
if [[ "${1:-}" == "--check" || "${2:-}" == "--check" ]]; then
    print -- "Benchmark launcher is ready."
    print -- "Project: $project_directory"
    print -- "Browser: $benchmark_url"
    exit 0
fi

if [[ "${1:-}" == "--restart" ]]; then
    "$python_executable" "$benchmark_directory/restart.py" "$benchmark_directory/app.py" || launch_error "The old benchmark could not be stopped."
fi

# Reopen a healthy Streamlit instance on the benchmark's dedicated port.
if "$python_executable" -c '
import sys
from urllib.request import urlopen
try:
    with urlopen("http://127.0.0.1:8502/_stcore/health", timeout=1) as response:
        healthy = response.status == 200 and response.read(32).strip() == b"ok"
except Exception:
    healthy = False
sys.exit(0 if healthy else 1)
'; then
    print -- "The benchmark is already running. Opening $benchmark_url"
    /usr/bin/open "$benchmark_url" || launch_error "The browser could not be opened."
    exit 0
fi

print -- "Starting the model extraction benchmark…"
print -- "The browser will open at $benchmark_url"
print -- "Keep this Terminal window open while using the benchmark."
print -- "Press Control-C here to stop the benchmark.\n"

# Foreground execution keeps logs visible and supports Control-C to stop cleanly.
"$python_executable" -m streamlit run "$benchmark_directory/app.py" \
    --server.port 8502 \
    --server.address 127.0.0.1 \
    --server.headless false \
    --browser.serverAddress localhost \
    --browser.gatherUsageStats false
launch_status=$?
if (( launch_status != 0 && launch_status != 130 )); then
    launch_error "Streamlit stopped with exit code $launch_status. See the message above."
fi
exit "$launch_status"
