# Local model and runtime

Pinned model and runtime downloads for the v2.0 workflow.

## Workflow data

```yaml
version: 1
model:
  name: Qwen3 1.7B Q4_K_M
  alias: policy-workflow-qwen3-1.7b
  filename: Qwen3-1.7B-Q4_K_M.gguf
  url: https://huggingface.co/ggml-org/Qwen3-1.7B-GGUF/resolve/daeb8e2d528a760970442092f6bf1e55c3b659eb/Qwen3-1.7B-Q4_K_M.gguf
  size: 1282439264
  sha256: d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5
runtime:
  release: b12004
  platforms:
    darwin-arm64:
      filename: llama-b12004-bin-macos-arm64.tar.gz
      url: https://github.com/ggml-org/llama.cpp/releases/download/b12004/llama-b12004-bin-macos-arm64.tar.gz
      size: 16493808
      sha256: be7e862d9313a975feb705635e20cedfe7d2f9a830e521bbdc64ca1bdb1cb207
    darwin-x86_64:
      filename: llama-b12004-bin-macos-x64.tar.gz
      url: https://github.com/ggml-org/llama.cpp/releases/download/b12004/llama-b12004-bin-macos-x64.tar.gz
      size: 12237615
      sha256: 4215b4d876fe072d2e6027bbe2c57837a838a45f704a4b7e38460bb572272f72
    win32-arm64:
      filename: llama-b12004-bin-win-cpu-arm64.zip
      url: https://github.com/ggml-org/llama.cpp/releases/download/b12004/llama-b12004-bin-win-cpu-arm64.zip
      size: 13049820
      sha256: 37ece59c077b79e8d6376ce23e4bc14f93852e43e5d6964abd6a033cf53923da
    win32-x86_64:
      filename: llama-b12004-bin-win-cpu-x64.zip
      url: https://github.com/ggml-org/llama.cpp/releases/download/b12004/llama-b12004-bin-win-cpu-x64.zip
      size: 24556404
      sha256: 2f78eb975c93f6d6caa3e0d2eca394368e7332008cfcafec2688806903dd83fc
server:
  host: 127.0.0.1
  port: 8080
  context_tokens: 2048
  startup_timeout_seconds: 180
```
