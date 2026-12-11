"""Account model discovery and conservative parsing of official OpenAI documentation.

No inferred prices or model-family defaults. Documentation markup can change:
ambiguous/missing information is explicitly unavailable, with last-good caching.
"""

from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from policy_mapping_v2.model_catalog.config import CACHE
from policy_mapping_v2.model_catalog.storage import atomic_json, digest, error_message, utc_now

DOCS = "https://developers.openai.com/api/docs"
PRICING_URL = f"{DOCS}/pricing"
MODEL_LIST_URL = "https://developers.openai.com/api/reference/resources/models/methods/list"
UNAVAILABLE = "Unavailable / Not verified"


class VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.links = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag == "a":
            self.links.extend(v for k, v in attrs if k == "href")
        if tag in {"p", "div", "tr", "td", "th", "h1", "h2", "h3", "li", "br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
        if tag in {"p", "div", "tr", "td", "th", "h1", "h2", "h3", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def visible_text(source):
    if "<html" in source.lower() or "<!doctype" in source.lower():
        parser = VisibleHTML()
        parser.feed(source)
        return "\n".join(s.strip() for s in "".join(parser.parts).splitlines() if s.strip())
    return re.sub(r"[`*_#]", "", source)


def fetch_official(url):
    allowed = {"developers.openai.com", "platform.openai.com"}
    if urlparse(url).scheme != "https" or urlparse(url).hostname not in allowed:
        raise ValueError("Only official OpenAI HTTPS documentation is allowed.")
    request = Request(url, headers={"User-Agent": "FAO-extraction-benchmark/1.0", "Accept": "text/markdown,text/html"})
    with urlopen(request, timeout=20) as response:
        if urlparse(response.url).hostname not in allowed:
            raise ValueError("Documentation redirected away from official OpenAI sources.")
        body = response.read(8_000_001)
        if len(body) > 8_000_000:
            raise ValueError("Documentation response exceeds limit.")
        return body.decode("utf-8")


def fetch_document(url, fetcher):
    """Official markdown is simpler to parse; HTML is an explicit fallback."""
    try:
        return fetcher(url + ".md")
    except Exception:
        return fetcher(url)


def parse_model_document(model_id, source, url, refreshed_at):
    text = visible_text(source)
    # Limit price parsing to the explicit model Text tokens / per-million section.
    price_section = re.search(r"Text tokens\s+(?:Per 1M tokens|Prices per 1M tokens)(.*?)(?:Modalities|Endpoints|Features|$)", text, re.S | re.I)
    prices = {}
    if price_section:
        for label, key in (("Input", "input"), ("Cached input", "cached_input"), ("Output", "output")):
            values = re.findall(rf"(?:^|\n)\s*{label}\s*\n\s*\$(\d+(?:\.\d+)?)\s*(?=\n|$)", price_section[1], re.I)
            if len(set(values)) == 1:
                prices[key] = float(values[0])
        # Some official markdown cards use a table instead of stacked labels.
        # Header-driven parsing refuses repeated input/output columns (tiers).
        lines = price_section[1].splitlines()
        table_rates = []
        for index, line in enumerate(lines):
            if "|" not in line:
                continue
            cells = [c.strip().casefold() for c in line.strip().strip("|").split("|")]
            if cells.count("input") != 1 or cells.count("output") != 1:
                continue
            if "cached input" not in cells:
                continue
            for row in lines[index + 1:]:
                if not row.strip():
                    break
                values = [c.strip() for c in row.strip().strip("|").split("|")]
                if len(values) != len(cells):
                    continue
                rates = {}
                for label, key in (("input", "input"), ("cached input", "cached_input"), ("output", "output")):
                    value = values[cells.index(label)]
                    if re.fullmatch(r"\$\d+(?:\.\d+)?", value):
                        rates[key] = float(value[1:])
                if "input" in rates and "output" in rates:
                    table_rates.append(rates)
        if table_rates:
            if len({json.dumps(r, sort_keys=True) for r in table_rates}) == 1 and not prices:
                prices = table_rates[0]
            elif any(any(key in prices and prices[key] != value for key, value in rate.items()) for rate in table_rates):
                prices = {}
    pricing_verified = "input" in prices and "output" in prices
    # Long-context multipliers, regional and other billing modes are deliberately
    # excluded from estimates unless the request satisfies the published base tier.
    threshold_match = re.search(r"(?:more than|over|above|exceeding)\s+([\d,.]+)\s*([KM]?)\s*(?:input\s+)?tokens", text, re.I)
    threshold = None
    if threshold_match:
        threshold = int(float(threshold_match[1].replace(",", "")) * {"": 1, "K": 1000, "M": 1000000}[threshold_match[2].upper()])
    conditional_pricing = bool(re.search(r"long.context|prompts with|regional processing|cache writes", text, re.I))
    structure = re.search(r"Structured outputs\s*\n\s*(Supported|Not supported)", text, re.I)
    image = re.search(r"(?:^|\n)Image\s*\n\s*(Input only|Input and output|Not supported)", text, re.I)
    # Merely listing an endpoint on a model card does not prove it is enabled.
    # A prose support statement is required; otherwise let the API verify access.
    response_supported = bool(re.search(r"(?:available via|supports?|use|using)[^.\n]{0,100}(?:Responses API|v1/responses)", text, re.I))
    endpoint = "responses" if response_supported else "unverified"
    structured = None if not structure else structure[1].lower() == "supported"
    vision = None if not image else image[1].lower() != "not supported"
    supported = False if structured is False or vision is False else (True if structured and vision and response_supported else None)
    efforts = []
    effort_sentence = re.search(r"reasoning\.effort.{0,60}supports([^\n.]+)", text, re.I)
    if effort_sentence:
        efforts = re.findall(r"\b(none|minimal|low|medium|high|xhigh|max)\b", effort_sentence[1])
    heading = re.search(r"(?:^|\n)(?:#\s*)?([^\n]+?) Model(?:\s*\||\s*\n)", text)
    return {
        "model_id": model_id, "name": heading[1] if heading else model_id,
        "endpoint": endpoint, "benchmark_supported": supported,
        "structured_outputs": structured, "vision": vision, "reasoning_efforts": efforts,
        "pricing": {"status": "verified" if pricing_verified else UNAVAILABLE,
            "currency": "USD", "unit": "per_million_tokens", "service_tier": "default",
            "input": prices.get("input"), "cached_input": prices.get("cached_input"),
            "output": prices.get("output"), "base_tier_max_input_tokens": threshold,
            "conditional_pricing": conditional_pricing,
            "scope": "Standard short-context text-token rates; regional and cache-write charges excluded",
            "source_url": url, "refreshed_at": refreshed_at},
        "documentation_url": url, "documentation_sha256": digest(source.encode()),
        "refreshed_at": refreshed_at,
    }


def unknown_model(model_id, timestamp=None):
    return {"model_id": model_id, "name": model_id, "endpoint": "unverified",
        "benchmark_supported": None, "structured_outputs": None, "vision": None,
        "reasoning_efforts": [], "refreshed_at": timestamp,
        "pricing": {"status": UNAVAILABLE, "input": None, "cached_input": None, "output": None}}


def load_catalog(path=CACHE / "catalog.json"):
    try:
        catalog = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(catalog, dict) or catalog.get("version") != 1 or not isinstance(catalog.get("models"), list):
            raise ValueError("Unsupported cache format")
        if not all(isinstance(m, dict) and isinstance(m.get("model_id"), str) and isinstance(m.get("pricing"), dict) for m in catalog["models"]):
            raise ValueError("Invalid cached model records")
        return catalog
    except (OSError, ValueError, TypeError):
        return {"version": 1, "models": [], "refreshed_at": None, "errors": [], "cached": False}


def sorted_model_ids(model_ids):
    """Numbered GPT versions first, numerically descending, followed by other IDs.

    This is version ordering, not an inference about quality or account access.
    """
    def key(model_id):
        match = re.match(r"^gpt-(\d+(?:\.\d+)*)", model_id, re.I)
        if match:
            version = tuple(int(part) for part in match[1].split("."))
            return (0, tuple(-part for part in version) + (0,) * max(0, 4 - len(version)), model_id.casefold())
        natural = tuple((0, -int(part)) if part.isdigit() else (1, part.casefold())
            for part in re.split(r"(\d+)", model_id))
        return (1, natural, model_id.casefold())
    return sorted(set(model_ids), key=key)


def refresh_catalog(client, path=CACHE / "catalog.json", fetcher=fetch_official, *, include_documentation=False):
    previous = load_catalog(path)
    timestamp = utc_now()
    errors = []
    try:
        available = sorted_model_ids(m.id for m in client.models.list())
    except Exception as exc:
        return {**previous, "cached": True, "errors": [{"component": "Account model discovery", "error": f"{type(exc).__name__}: {error_message(exc)}"}]}
    if not include_documentation:
        old = {m["model_id"]: m for m in previous["models"]}
        entries = [{**old.get(model_id, unknown_model(model_id, timestamp)), "name": model_id,
            "account_available": True, "account_refreshed_at": timestamp} for model_id in available]
        result = {"version": 1, "refreshed_at": timestamp, "models": entries, "cached": False,
            "errors": [], "refresh_scope": "model_names_only", "sources": [MODEL_LIST_URL]}
        atomic_json(Path(path), result)
        return result
    docs = {}
    urls = {}
    for name, url in (("pricing", PRICING_URL), ("models", f"{DOCS}/models/all")):
        try:
            source = fetch_document(url, fetcher)
            docs[name] = source
        except Exception as exc:
            errors.append({"component": name, "error": f"{type(exc).__name__}: {error_message(exc)}"})
    # Only map snapshots to base cards where the official catalog links that ID.
    links = re.findall(r"(?:https://developers\.openai\.com)?/api/docs/models/([A-Za-z0-9._-]+)", docs.get("models", ""))
    slugs = set(links)
    for model_id in available:
        if re.fullmatch(r"[A-Za-z0-9._-]{1,128}", model_id):
            urls[model_id] = f"{DOCS}/models/{model_id}"
    old = {m["model_id"]: m for m in previous["models"]}

    def retrieve(model_id):
        if model_id not in urls:
            return unknown_model(model_id, timestamp), None
        url = urls[model_id]
        try:
            source = fetch_document(url, fetcher)
            entry = parse_model_document(model_id, source, url, timestamp)
            # Reject a generic landing page returned with HTTP 200 for an unknown ID.
            if model_id not in source:
                raise ValueError("Official page does not identify this exact model ID")
            entry["account_available"] = True
            entry["account_refreshed_at"] = timestamp
            if entry["pricing"].get("status") != "verified" and model_id in old and old[model_id]["pricing"].get("status") == "verified":
                entry["pricing"] = {**old[model_id]["pricing"], "cached": True}
            return entry, source
        except Exception as exc:
            item = {**old.get(model_id, unknown_model(model_id, timestamp)), "account_available": True,
                "account_refreshed_at": timestamp, "documentation_cached": model_id in old,
                "refresh_error": f"{type(exc).__name__}: {error_message(exc)}"}
            return item, None

    with ThreadPoolExecutor(max_workers=6) as executor:
        results = list(executor.map(retrieve, available))
    entries = []
    for (entry, source) in results:
        entries.append(entry)
        if source:
            docs[f"model-{digest(entry['model_id'])[:16]}"] = source
        elif entry.get("refresh_error"):
            errors.append({"component": entry["model_id"], "error": entry["refresh_error"]})
    result = {"version": 1, "refreshed_at": timestamp, "models": entries,
        "cached": False, "errors": errors, "sources": [MODEL_LIST_URL, PRICING_URL, f"{DOCS}/models/all"],
        "official_catalog_model_count": len(slugs)}
    # Raw official sources allow auditing the snapshot without guessing table modes.
    for name, source in docs.items():
        source_path = Path(path).parent / "sources" / f"{name}.txt"
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_text(source, encoding="utf-8")
    atomic_json(Path(path), result)
    return result


def estimate_cost(pricing, calls, pages, records):
    unavailable = {"status": UNAVAILABLE, "input_cost": None, "cached_input_cost": None,
        "output_cost": None, "total_estimated_cost": None, "cost_per_page": None,
        "cost_per_record": None}
    if pricing.get("status") != "verified":
        return {**unavailable, "reason": "No verified pricing snapshot."}
    totals = {"input_cost": 0.0, "cached_input_cost": 0.0, "output_cost": 0.0}
    for call in calls:
        usage = call.get("usage")
        if usage is None:
            return {**unavailable, "reason": "At least one API attempt has unreported usage; total cannot be verified."}
        tokens = usage["input_tokens"]
        cached = usage.get("cached_input_tokens", 0)
        threshold = pricing.get("base_tier_max_input_tokens")
        if (threshold and tokens > threshold) or (pricing.get("conditional_pricing") and threshold is None):
            return {**unavailable, "reason": "Conditional/long-context pricing cannot be verified for these requests."}
        if usage.get("cache_write_tokens", 0):
            return {**unavailable, "reason": "Cache-write charges require a separate verified rate."}
        if cached and pricing.get("cached_input") is None:
            return {**unavailable, "reason": "Cached input rate unavailable."}
        if cached > tokens or cached < 0:
            return {**unavailable, "reason": "Invalid token accounting."}
        totals["input_cost"] += (tokens - cached) * pricing["input"] / 1e6
        totals["cached_input_cost"] += cached * (pricing.get("cached_input") or 0) / 1e6
        totals["output_cost"] += usage["output_tokens"] * pricing["output"] / 1e6
    total = sum(totals.values())
    return {"status": "Estimated USD", **totals, "total_estimated_cost": total,
        "cost_per_page": total / pages if pages else None,
        "cost_per_record": total / records if records else None,
        "scope": pricing.get("scope", "Standard text-token charges")}
