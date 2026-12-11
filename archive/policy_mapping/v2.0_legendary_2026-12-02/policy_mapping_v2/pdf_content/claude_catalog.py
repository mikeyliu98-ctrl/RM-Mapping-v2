"""Claude account discovery and provider-local, conservatively verified pricing."""

from copy import deepcopy
import json
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from policy_mapping_v2.model_catalog.catalog import visible_text, UNAVAILABLE
from policy_mapping_v2.pdf_content.config import CACHE, DEFAULT_CLAUDE_MODEL_ID
from policy_mapping_v2.pdf_content.storage import atomic_json, digest, error_message, utc_now

MODEL_LIST_URL = "https://platform.claude.com/docs/en/api/models/list"
MODEL_URL = "https://platform.claude.com/docs/en/models/haiku-5-5/overview"
SEED = Path(__file__).with_name("claude_models.json")


def unknown_model(model_id):
    return {"model_id":model_id, "name":model_id, "provider":"claude", "account_available":None,
        "vision":None, "structured_outputs":None, "reasoning_efforts":[],
        "pricing":{"status":UNAVAILABLE, "input":None, "cached_input":None, "output":None},
        "documentation_url":None}


def load_catalog(path=None):
    path = Path(path or CACHE/"claude-catalog.json")
    if path.is_file():
        try:
            catalog = json.loads(path.read_text())
            if catalog.get("provider") != "claude":
                raise ValueError("Wrong provider catalog")
            return catalog
        except (ValueError, OSError):
            pass
    return {"version":1, "provider":"claude", "refreshed_at":None, "errors":[], "cached":True,
        "models":json.loads(SEED.read_text()), "sources":[MODEL_URL],
        "discovery_note":"Bundled documentation snapshot; account access is checked by Refresh Claude Models or the API"}


def fetch_official(url):
    allowed = {"platform.claude.com", "docs.anthropic.com"}
    if urlparse(url).scheme != "https" or urlparse(url).hostname not in allowed:
        raise ValueError("Only official Claude HTTPS documentation is allowed")
    request = Request(url, headers={"User-Agent":"PDF-content-benchmark/1.23", "Accept":"text/markdown,text/html"})
    with urlopen(request, timeout=20) as response:
        if urlparse(response.url).hostname not in allowed:
            raise ValueError("Claude documentation redirected outside official sources")
        body = response.read(8_000_001)
        if len(body) > 8_000_000:
            raise ValueError("Documentation exceeds size limit")
        return body.decode("utf-8")


def parse_pricing(model_id, source, url, checked):
    """Accept one explicit flat pricing table. Ambiguous tiers stay unavailable."""
    text = visible_text(source)
    if model_id not in source or not re.search(r"(?:1M|million|MTok)", text, re.I):
        raise ValueError("No exact model ID and per-million pricing basis in documentation")
    rates = {}
    labels = {"input":"input", "output":"output", "cache read":"cached_input", "5m cache write":"cache_write"}
    for label,key in labels.items():
        values = re.findall(rf"(?:^|\n)\s*{re.escape(label)}\s*\|?\s*\n?\s*\$(\d+(?:\.\d+)?)\s*(?:/\s*(?:MTok|1M tokens))?\s*(?=\n|\||$)",text,re.I)
        if len(values) == 1:
            rates[key] = float(values[0])
    if not {"input","output"}.issubset(rates) or re.search(r"prompts (?:over|up to)|long.context|regional processing",text,re.I):
        raise ValueError("Claude pricing is missing or conditional; retain the last verified snapshot")
    return {"status":"verified", **rates, "currency":"USD", "unit":"per_million_tokens",
        "source_url":url, "refreshed_at":checked, "documentation_sha256":digest(source.encode()),
        "scope":"Standard Claude API rates; batch and regional premiums excluded"}


def refresh_catalog(client, *, verify_pricing=False, path=None, fetcher=fetch_official):
    path = Path(path or CACHE/"claude-catalog.json")
    previous = load_catalog(path); checked = utc_now()
    try:
        discovered = client.models.list()
    except Exception as exc:
        return {**previous, "cached":True, "errors":[{"component":"Claude account model discovery", "error":error_message(exc)}]}
    old = {e["model_id"]:e for e in previous["models"]}
    entries, errors = [], []
    for model in discovered:
        data = model if isinstance(model, dict) else vars(model)
        model_id = data["id"]
        if not re.fullmatch(r"claude-[A-Za-z0-9._-]{1,120}",model_id):
            continue
        entry = deepcopy(old.get(model_id, unknown_model(model_id)))
        entry.update(name=data.get("display_name",model_id), account_available=True, account_refreshed_at=checked)
        capabilities = data.get("capabilities") or {}
        if capabilities:
            entry["capabilities_snapshot"] = deepcopy(capabilities)
            for source_key,key in (("image_input","vision"),("structured_outputs","structured_outputs")):
                if source_key in capabilities:entry[key] = capabilities[source_key].get("supported")
            effort = capabilities.get("effort")
            if effort is not None:
                entry["reasoning_efforts"] = [e for e in ("low","medium","high","xhigh","max")
                    if effort.get("supported") and effort.get(e,{}).get("supported")]
                entry["reasoning_support_basis"] = "Account Models API capabilities"
        if data.get("max_tokens"):entry["max_output_tokens"] = data["max_tokens"]
        if verify_pricing:
            url = entry.get("documentation_url") or f"https://platform.claude.com/docs/en/models/{model_id.removeprefix('claude-')}/overview"
            try:
                source = fetcher(url)
                pricing = parse_pricing(model_id,source,url,checked)
                entry.update(pricing=pricing,documentation_url=url,refreshed_at=checked)
                atomic_json(path.parent/"claude-sources"/(digest(url)+".json"), {"url":url,"checked_at":checked,"source":source})
            except Exception as exc:
                entry["refresh_error"] = error_message(exc)
                if entry["pricing"].get("status") == "verified":
                    entry["pricing"]["cached"] = True
                errors.append({"component":model_id+" pricing", "error":error_message(exc)})
        entries.append(entry)
    result = {"version":1,"provider":"claude","refreshed_at":checked,"models":entries,"cached":False,
        "errors":errors,"sources":[MODEL_LIST_URL],"refresh_scope":"pricing_and_models" if verify_pricing else "model_names_only"}
    atomic_json(path,result)
    return result
