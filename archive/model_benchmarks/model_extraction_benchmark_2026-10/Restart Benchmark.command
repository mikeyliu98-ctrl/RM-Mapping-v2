#!/bin/zsh
# Double-click to stop the old server and launch the current benchmark code.
benchmark_directory=${0:A:h}
exec "$benchmark_directory/Launch Benchmark.command" --restart "$@"
