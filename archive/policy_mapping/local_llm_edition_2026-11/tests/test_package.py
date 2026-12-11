import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from local_LLM_policy_mapping.build_package import PACKAGE, build


def test_portable_package_loads_the_same_profile_from_a_new_folder(tmp_path):
    from policy_mapping_workflow.profiles import LATEST_PROFILE, load_profile

    archive = build(tmp_path / "Portable package.zip")
    assert archive.stat().st_size < 5_000_000
    with ZipFile(archive) as bundle:
        files = set(bundle.namelist())
        assert f"{PACKAGE}/Launch Local Policy Mapping.cmd" in files
        cpu_launcher = bundle.read(f"{PACKAGE}/Launch Local Policy Mapping (CPU).cmd").decode()
        assert '"%~dp0Launch Local Policy Mapping.cmd" --cpu' in cpu_launcher
        gpu_launcher = bundle.read(f"{PACKAGE}/Launch Local Policy Mapping (GPU).cmd").decode()
        assert '"%~dp0Launch Local Policy Mapping.cmd" --gpu' in gpu_launcher
        compact_gpu_launcher = bundle.read(f"{PACKAGE}/Launch Local Policy Mapping (GPU 6 GB).cmd").decode()
        assert '"%~dp0Launch Local Policy Mapping.cmd" --gpu --context 24576' in compact_gpu_launcher
        assert all(f'LLAMA_ARG_CACHE_TYPE_{part}=q8_0' in compact_gpu_launcher for part in ("K", "V"))
        assert f"{PACKAGE}/Extraction performance.html" in files
        assert f"{PACKAGE}/local_LLM_policy_mapping/bootstrap-windows.ps1" in files
        assert bundle.getinfo(f"{PACKAGE}/Launch Local Policy Mapping.command").external_attr >> 16 & 0o111
        guide = bundle.read(f"{PACKAGE}/Download setup files.html").decode()
        assert "local_LLM_policy_mapping/models/docling/docling-project--docling-layout-heron/model.safetensors" in guide
        assert "ModelScope mirror" in guide
        assert "runtime/downloads/llama-b12004-bin-win-vulkan-x64.zip" in guide
        excluded = {".env", ".venv", ".venv-macos", ".venv-windows", "corpora", "outputs", "runtime", "models"}
        assert all(excluded.isdisjoint(Path(file).parts) for file in files)
        bundle.extractall(tmp_path / "A new location")

    moved = tmp_path / "A new location" / PACKAGE
    expected = load_profile(LATEST_PROFILE)["sha256"]
    script = """
from pathlib import Path
import sys
from policy_mapping_workflow.controller import OUTPUTS, _code_provenance
from policy_mapping_workflow.profiles import LATEST_PROFILE, load_profile
assert load_profile(LATEST_PROFILE)["sha256"] == sys.argv[1]
assert OUTPUTS == Path.cwd() / "local_LLM_policy_mapping" / "outputs"
assert "local_LLM_policy_mapping/client.py" in _code_provenance(local=True)["files"]
"""
    environment = {**os.environ, "POLICY_WORKFLOW_VERSION": "v2.0", "POLICY_WORKFLOW_LOCAL_ONLY": "1"}
    environment.pop("PYTHONPATH", None)
    subprocess.run([sys.executable, "-c", script, expected], cwd=moved, env=environment, check=True)
