"""Every filesystem location the workflow uses, defined once."""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent

OUTPUTS = PACKAGE_ROOT / "outputs"          # one folder per workflow run
CACHE = PACKAGE_ROOT / "cache"              # model catalogues and pricing snapshots
RULES = PACKAGE_ROOT / "rules"              # rulebooks, methodology, Roadmap criteria
ROADMAP = RULES / "roadmap"
RULEBOOKS = RULES / "rulebooks"
METHODOLOGY = RULES / "methodology"
TERMINOLOGY = RULES / "terminology"
LOCAL_LLM = PACKAGE_ROOT / "local_llm"      # optional llama.cpp model, runtime and settings
