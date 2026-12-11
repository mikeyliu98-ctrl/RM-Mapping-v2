# Windows launcher verification

Added a Windows `.cmd` launcher, standard-library Python setup helper, separate `.venv-windows` environment, and a VS Code workspace with a default build task. The existing Mac launcher is unchanged. No dependency installation or model request was performed during this verification.

From the project root in Windows PowerShell:

```powershell
& ".\policy_mapping_workflow\Launch Policy Workflow.cmd"
```

First launch needs Python 3.12+ and internet access for the project's requirements. It creates the environment, installs dependencies, validates imports, then invokes the existing browser-opening launcher. Existing healthy servers are reused. Setup can be run separately with `--setup-only`; `--refresh-dependencies` repeats dependency installation. Failed/interrupted installations are not marked complete. Script-relative paths and subprocess argument lists support project paths containing spaces. The batch file uses CRLF line endings. The optional Windows VS Code workspace selects the Windows interpreter and exposes launch through Ctrl+Shift+B without activating a PowerShell script or changing execution policy.

The workflow controller previously imported Unix-only `fcntl` at module load, which would fail on Windows. It now delegates to a small cross-platform helper: Windows uses a nonblocking `msvcrt` byte lock, Unix retains its `flock` behavior. All workers lock the same first byte regardless of file length/append position, and closing the handle releases the lock. Unexpected OS errors remain errors rather than being misreported as another worker.

**139 workflow tests passed**, including 14 Windows setup/lock contract cases. These cover first setup, environment reuse, changed requirements, explicit refresh, missing dependencies, failed-install recovery, setup-only, launch, Python-version validation, byte-lock position/contention/error cleanup, import without `fcntl`, and the VS Code task. Existing cross-process locking, controller, console, extraction and full mapping/export tests also pass. Compilation and CLI help checks passed.

Validation ran on macOS with simulated Windows setup/API paths. There is no Windows, PowerShell or Wine runtime in this workspace; native `.cmd`/VS Code execution and the real Windows lock must still be checked on a Windows computer. No claim of native Windows execution is made.

References: [Python Windows locking](https://docs.python.org/3/library/msvcrt.html#msvcrt.locking) and [Python virtual environments](https://docs.python.org/3/library/venv.html).
