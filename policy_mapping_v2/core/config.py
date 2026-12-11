"""Central configuration for the Policy Mapping Rules v2.6 package."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re


from policy_mapping_v2.paths import METHODOLOGY, OUTPUTS, ROADMAP, RULEBOOKS, TERMINOLOGY

ROOT = OUTPUTS.parent

RULES_VERSION = "2.6"
METHODOLOGY_VERSION = "2.1"

PROMPT_PATHS = {
    "action_extraction": RULEBOOKS / "v2.6" / "agent_1_action_extraction_v2.6.txt",
    "target_extraction": RULEBOOKS / "v2.6" / "agent_2_target_extraction_v2.6.txt",
    "action_matching": RULEBOOKS / "v2.6" / "agent_3_action_matching_v2.6.txt",
    "target_matching": RULEBOOKS / "v2.6" / "agent_4_target_matching_v2.6.txt",
    "adversarial_validation": RULEBOOKS / "v2.6" / "agent_5_adversarial_validation_v2.6.txt",
    "extraction_validation": RULEBOOKS / "v2.6" / "agent_5_adversarial_validation_v2.6.txt",
    "mapping_validation": RULEBOOKS / "v2.6" / "agent_5_adversarial_validation_v2.6.txt",
    "omission_audit": RULEBOOKS / "v2.6" / "agent_5_adversarial_validation_v2.6.txt",
    "zero_row_challenge": RULEBOOKS / "v2.6" / "agent_5_adversarial_validation_v2.6.txt",
}

METHODOLOGY_PATH = METHODOLOGY / "methodological_note_v2.1.txt"
ROADMAP_ACTIONS_PATH = ROADMAP / "roadmap_actions_v2.6.json"


# Current recommended text models are convenient defaults. Any account-enabled
# Responses API model ID may also be entered in the website or API.
MODEL_OPTIONS = (
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gpt-5.6-luna",
    "gpt-5.5",
    "gpt-5.4",
)
REASONING_OPTIONS = ("none", "low", "medium", "high", "xhigh", "max")
_MODEL_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{1,127}$")


@dataclass(frozen=True, slots=True)
class AgentModelConfiguration:
    """Run-scoped model choices for the five analytical agents."""

    agent_1_model: str = "gpt-5.6-terra"
    agent_1_reasoning: str = "medium"
    agent_2_model: str = "gpt-5.6-terra"
    agent_2_reasoning: str = "medium"
    agent_3_model: str = "gpt-5.6-terra"
    agent_3_reasoning: str = "medium"
    agent_4_model: str = "gpt-5.6-terra"
    agent_4_reasoning: str = "medium"
    agent_5_model: str = "gpt-5.6-sol"
    agent_5_reasoning: str = "high"

    def __post_init__(self) -> None:
        for field_name, value in asdict(self).items():
            if field_name.endswith("_model"):
                if not _MODEL_ID_PATTERN.fullmatch(value.strip()):
                    raise ValueError(f"Invalid OpenAI model ID for {field_name}: {value!r}")
            elif value not in REASONING_OPTIONS:
                raise ValueError(
                    f"Invalid reasoning effort for {field_name}: {value!r}; "
                    f"choose one of {', '.join(REASONING_OPTIONS)}"
                )

    def audit_dict(self) -> dict[str, str]:
        return asdict(self)


DEFAULT_AGENT_MODELS = AgentModelConfiguration()

# Backwards-compatible constants remain useful for imports, but every pipeline
# run receives an immutable run-scoped model configuration.
ACTION_EXTRACTION_MODEL = DEFAULT_AGENT_MODELS.agent_1_model
ACTION_EXTRACTION_REASONING_EFFORT = DEFAULT_AGENT_MODELS.agent_1_reasoning
TARGET_EXTRACTION_MODEL = DEFAULT_AGENT_MODELS.agent_2_model
TARGET_EXTRACTION_REASONING_EFFORT = DEFAULT_AGENT_MODELS.agent_2_reasoning
ACTION_MATCHING_MODEL = DEFAULT_AGENT_MODELS.agent_3_model
ACTION_MATCHING_REASONING_EFFORT = DEFAULT_AGENT_MODELS.agent_3_reasoning
TARGET_MATCHING_MODEL = DEFAULT_AGENT_MODELS.agent_4_model
TARGET_MATCHING_REASONING_EFFORT = DEFAULT_AGENT_MODELS.agent_4_reasoning
VALIDATION_MODEL = DEFAULT_AGENT_MODELS.agent_5_model
VALIDATION_REASONING_EFFORT = DEFAULT_AGENT_MODELS.agent_5_reasoning


# Document isolation, bounded page batches, retries, and concurrency.
DOCUMENT_EXTRACTION_WORKERS = 3
DOCUMENT_MATCHING_WORKERS = 3
CHUNK_TARGET_CHARACTERS = 22_000
CHUNK_MAX_CHARACTERS = 30_000
CHUNK_MAX_PRIMARY_UNITS = 6
CHUNK_CONTEXT_UNITS_BEFORE = 1
CHUNK_CONTEXT_UNITS_AFTER = 1
MIN_TEXT_CHARACTERS_PER_PDF_PAGE = 80
MAX_IMAGES_PER_REQUEST = 6
MAX_STRUCTURED_ATTEMPTS = 3
MAX_CHUNK_SPLIT_DEPTH = 4
REQUEST_MAX_OUTPUT_TOKENS = 32_000
REQUEST_TIMEOUT_SECONDS = 900
RETRY_BASE_DELAY_SECONDS = 2.0
MATCH_BATCH_SIZE = 6
VALIDATION_BATCH_SIZE = 6
ROADMAP_RETRIEVAL_CANDIDATES = 3
ROADMAP_OPTIONS_TO_EVALUATE = 3
OMISSION_AUDIT_MAX_PASSES = 3
RENDER_ALL_PDF_PAGES = True
PDF_RENDER_DPI = 144
KEEP_DOCUMENT_SANDBOXES = False


# Same-document terminology context is always available. Deployments may add
# versioned AGROVOC/FAOTERM snapshots to this directory without changing code.
TERMINOLOGY_CACHE_DIRECTORY = TERMINOLOGY
TERMINOLOGY_SERVICE_MODE = "same_document_and_versioned_cache"


MAX_UPLOAD_MB = 80
ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt"}
OUTPUT_DIRECTORY = OUTPUTS


ACTION_COLUMNS = [
    "country",
    "domain",
    "links_to_which_Roadmap_Action",
    "links_to_which_Roadmap_Action_number",
    "policy_action",
    "year",
    "policy_document",
    "page_or_section",
    "publisher",
    "instrument_type",
    "evidence_quote",
    "alignment_with_roadmap",
    "explanation",
]

# general-v1 and later profiles add the optional second linkage to Policy Actions,
# in the same position as on Policy Targets. Older profiles keep ACTION_COLUMNS.
ACTION_COLUMNS_WITH_SECONDARY = [
    *ACTION_COLUMNS[:4], "second_Roadmap_Action_linkage", *ACTION_COLUMNS[4:],
]

TARGET_COLUMNS = [
    "country",
    "domain",
    "links_to_which_Roadmap_Action",
    "links_to_which_Roadmap_Action_number",
    "second_Roadmap_Action_linkage",
    "target_description",
    "target",
    "by_when",
    "baseline_value",
    "baseline_year",
    "target_numeric_value",
    "units",
    "target_context",
    "year",
    "policy_document",
    "page_or_section",
    "publisher",
    "evidence_quote",
    "alignment_with_roadmap",
    "explanation",
]
