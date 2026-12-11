from hashlib import sha256
import json
from types import SimpleNamespace

import huggingface_hub

from local_LLM_policy_mapping import prepare_docling


def spec(path, content, **source):
    return {"path": path, "size": len(content), "sha256": sha256(content).hexdigest(), **source}


def test_retry_reuses_verified_manual_files_and_repairs_a_bad_copy(tmp_path, monkeypatch):
    (tmp_path / "config.json").write_bytes(b"verified manual download")
    (tmp_path / "model.safetensors").write_bytes(b"bad bytes")
    cached = tmp_path.parent / "cached-processor.json"
    cached.write_bytes(b"cached from the Hub")
    manifest = [
        spec("config.json", b"verified manual download"),
        spec("model.safetensors", b"corrected"),
        spec("preprocessor_config.json", b"cached from the Hub", repo="docling-project/example",
             revision="revision", filename="preprocessor_config.json"),
    ]
    transfers = []

    def fetch(repo, name, *, revision, token, local_files_only):
        assert (repo, name, revision) == ("docling-project/example", "preprocessor_config.json", "revision")
        assert token is False and local_files_only
        return str(cached)

    def download(asset, destination):
        transfers.append(asset["path"])
        destination.write_bytes(b"corrected")

    monkeypatch.setattr(prepare_docling, "load_assets", lambda _: manifest)
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", fetch)
    monkeypatch.setattr(prepare_docling, "use_windows_trust", lambda: None)
    monkeypatch.setattr(prepare_docling, "download_asset", download)
    for _ in range(2):
        prepare_docling.main(tmp_path)

    assert transfers == ["model.safetensors"]
    assert (tmp_path / "config.json").read_bytes() == b"verified manual download"
    assert (tmp_path / "preprocessor_config.json").read_bytes() == b"cached from the Hub"


def test_windows_trust_installs_only_when_missing(monkeypatch):
    actions = []

    def load(name):
        assert name == "truststore"
        if "install" not in actions:
            raise ModuleNotFoundError(name=name)
        return SimpleNamespace(inject_into_ssl=lambda: actions.append("configure"))

    def install(command, *, check):
        assert command[1:4] == ["-m", "pip", "install"]
        assert command[-1].startswith("truststore")
        assert check
        actions.append("install")

    monkeypatch.setattr(prepare_docling, "import_module", load)
    monkeypatch.setattr(prepare_docling.subprocess, "run", install)
    prepare_docling.use_windows_trust()
    prepare_docling.use_windows_trust()

    assert actions == ["install", "configure", "configure"]


def test_prepared_windows_assets_can_open_offline_without_installing_truststore(tmp_path, monkeypatch):
    (tmp_path / "existing-model").write_bytes(b"cached")
    (tmp_path / ".prepared.json").write_text(json.dumps({
        "versions": {"docling": "test", "rapidocr": "test"},
        "files": {"existing-model": 6},
    }), encoding="utf-8")

    def unexpected_network_setup():
        raise AssertionError("Prepared assets should bypass download setup")

    monkeypatch.setattr(prepare_docling, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(prepare_docling, "version", lambda name: "test")
    monkeypatch.setattr(prepare_docling, "load_assets", lambda _: [spec("existing-model", b"cached")])
    monkeypatch.setattr(prepare_docling, "use_windows_trust", unexpected_network_setup)
    prepare_docling.main(tmp_path)
