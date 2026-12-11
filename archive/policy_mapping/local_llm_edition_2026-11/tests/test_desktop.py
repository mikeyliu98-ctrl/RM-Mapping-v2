from contextlib import nullcontext
import sys
from zipfile import ZipFile

from local_LLM_policy_mapping import bootstrap, hardware
from local_LLM_policy_mapping.build_package import CLEAN_PACKAGE, build
from policy_mapping_workflow import local_setup


def test_clean_launch_opens_browser_without_fetching_assets(monkeypatch):
    def unexpected(*_args, **_kwargs):
        raise AssertionError("Browser bootstrap attempted model setup")

    calls = []
    monkeypatch.setattr(sys, "argv", ["bootstrap", "--browser-setup"])
    monkeypatch.setattr(local_setup, "platform_key", lambda: "win32-x86_64")
    monkeypatch.setattr(local_setup, "setup_lock", lambda _: nullcontext())
    monkeypatch.setattr(bootstrap, "ensure_environment", lambda *_: "python.exe")
    monkeypatch.setattr(bootstrap, "download_asset", unexpected)
    monkeypatch.setattr(bootstrap, "ensure_llama", unexpected)
    monkeypatch.setattr(bootstrap.subprocess, "run", unexpected)
    monkeypatch.setattr(bootstrap.subprocess, "call", lambda command, **kw: calls.append((command, kw)) or 0)
    assert bootstrap.main() == 0
    command, kwargs = calls[0]
    assert command[1:4] == ["-m", "streamlit", "run"]
    assert command[4].endswith("desktop.py")
    assert kwargs["env"]["POLICY_WORKFLOW_LOCAL_ONLY"] == "1"


def test_rtx_laptop_plan_prefers_dedicated_gpu_and_keeps_cpu_fallback():
    system = hardware.Hardware("Intel i7-13850HX", 20, 28, 32768, 7200, ("Intel UHD", "NVIDIA RTX A1000"))
    integrated = hardware.Device("Vulkan0", "Intel UHD", 16384, 15500)
    rtx = hardware.Device("Vulkan1", "NVIDIA RTX A1000 6GB Laptop GPU", 6144, 5650)
    assert hardware.choose_device([integrated, rtx], "Vulkan") == rtx
    assert hardware.choose_plan(system, "2B", rtx) == hardware.Plan(24576, "q8_0", 8, 4)
    assert hardware.choose_plan(system, "4B", rtx) == hardware.Plan(16384, "q8_0", 8, 4)
    assert hardware.choose_plan(system, "2B") == hardware.Plan(16384, "f16", 16, 4)


def test_clean_release_keeps_models_and_runtime_out_of_zip(tmp_path):
    archive = build(tmp_path / "Clean release.zip", clean=True)
    assert archive.stat().st_size < 5_000_000
    with ZipFile(archive) as bundle:
        prefix = f"{CLEAN_PACKAGE}/"
        names = {name.removeprefix(prefix) for name in bundle.namelist()}
        assert {name for name in names if "/" not in name} == {
            "Launch Local Policy Mapping.cmd", "Launch Local Policy Mapping.command", "START HERE.txt"}
        assert "App/local_LLM_policy_mapping/light-vision-assets.json" in names
        assert "Support/Extraction performance.html" in names
        assert "--browser-setup" in bundle.read(prefix + "Launch Local Policy Mapping.cmd").decode()
        assert not any(part in {"runtime", "models", "outputs", "dist"} for name in names for part in name.split("/"))
