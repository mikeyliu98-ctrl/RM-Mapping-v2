"""Resolve verifier citations against the source material actually transmitted.

Reference normalization is bookkeeping, not a test of transcription fidelity.
Raw citations are retained alongside each exact reference, expanded native range,
or retained-region alias. An alias identifies a covering transmitted view; it
never claims that the separately retained crop itself was sent to the model.
"""

from copy import deepcopy
import math
import re

EVIDENCE_REFERENCE_VERSION = "source-evidence-references-v1"
MAX_NATIVE_RANGE = 1000
_NATIVE_RANGE = re.compile(r"^(N\d+)\s*(?:-|\u2013|through|to)\s*(N\d+)$")
_PAGE_IMAGE = re.compile(r"(?:^|/)page-(\d+)(?:[.-]|$)")
_HASH = re.compile(r"^[0-9a-f]{64}$")


def _bbox(value):
    if not isinstance(value, dict) or set(value) != {"x0", "y0", "x1", "y1"}:
        return None
    coordinates = [value[k] for k in ("x0", "y0", "x1", "y1")]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in coordinates):
        return None
    if value["x0"] >= value["x1"] or value["y0"] >= value["y1"]:
        return None
    return value


def _same_page_ref(ref, number):
    if not isinstance(ref, str):
        return False
    match = _PAGE_IMAGE.search(ref)
    return bool(match and int(match.group(1)) == number)


def _covers(outer, inner):
    return (outer["x0"] <= inner["x0"] and outer["y0"] <= inner["y0"] and
            outer["x1"] >= inner["x1"] and outer["y1"] >= inner["y1"])


def _area(box):
    return (box["x1"] - box["x0"]) * (box["y1"] - box["y0"])


def build_evidence_allowlist(prepared, manifest):
    """Return an explicit, page-scoped evidence contract without changing inputs.

    Native IDs require native-text transmission. Image aliases require known
    same-page geometry and hashes, plus one individually transmitted view that
    covers the entire region. Several partial views are never combined to claim
    coverage. The full PDF, when transmitted, has its own page-scoped reference.
    """
    number = prepared["pdf_page_number"]
    if manifest["pdf_page_number"] != number:
        raise ValueError("Evidence manifest uses the wrong actual PDF page")
    kinds = manifest["input_kinds"]
    regions = prepared.get("source_regions", [])
    native = sorted({r["region_id"] for r in regions if kinds.get("native_text") and
                     r.get("kind", "").startswith("native_")})
    sources = {}
    for source in prepared.get("source_images", []):
        ref = source.get("ref")
        if ref in sources:
            raise ValueError("Evidence source image references must be unique")
        sources[ref] = source
    views = []
    for view in manifest.get("transmitted_images", []):
        source = sources.get(view.get("ref"))
        if (not kinds.get("page_images") or source is None or
                not _same_page_ref(view.get("ref"), number) or
                not _HASH.fullmatch(str(view.get("sha256", ""))) or
                any(view.get(key) != source.get(key) for key in ("bbox", "sha256", "kind"))):
            raise ValueError("Transmitted evidence view differs from its prepared source")
        if any(v["ref"] == view["ref"] for v in views):
            raise ValueError("Transmitted evidence view references must be unique")
        views.append(deepcopy(view))
    views.sort(key=lambda v: v["ref"])
    transmitted = {v["ref"] for v in views}
    aliases = []
    for source in sources.values():
        retained_box = _bbox(source.get("bbox"))
        if (source.get("ref") in transmitted or retained_box is None or
                not _same_page_ref(source.get("ref"), number) or
                not _HASH.fullmatch(str(source.get("sha256", "")))):
            continue
        covering = [v for v in views if _bbox(v.get("bbox")) is not None and
                    _covers(v["bbox"], retained_box)]
        if not covering:
            continue
        # Deterministic preference for the most focused whole-region view.
        view = min(covering, key=lambda v: (_area(v["bbox"]), v["ref"]))
        references = [source["ref"]]
        if kinds.get("native_text") and source.get("region_id") and any(
                r.get("region_id") == source["region_id"] and r.get("bbox") == retained_box
                for r in regions):
            references.append(source["region_id"])
        for reference in references:
            aliases.append({"raw_reference": reference, "normalized_reference": view["ref"],
                "retained_source_ref": source["ref"], "retained_source_sha256": source["sha256"],
                "retained_bbox": deepcopy(retained_box), "transmitted_view_sha256": view["sha256"],
                "transmitted_bbox": deepcopy(view["bbox"]),
                "relationship": "retained_region_covered_by_transmitted_view",
                "retained_crop_transmitted": False})
    if prepared.get("content_rules_version", 1) >= 2:
        mapped = {alias["raw_reference"] for alias in aliases}
        for region in regions:
            identity, measured = region.get("region_id"), _bbox(region.get("bbox"))
            if not kinds.get("native_text") and region.get("kind") not in {"visual_region", "visual_ocr_location"}:
                continue
            if not identity or identity in mapped or identity in native or measured is None:
                continue
            covering = [view for view in views if _bbox(view.get("bbox")) and _covers(view["bbox"], measured)]
            if not covering:
                continue
            view = min(covering, key=lambda v: (_area(v["bbox"]), v["ref"]))
            aliases.append({"raw_reference": identity, "normalized_reference": view["ref"],
                "source_region_id": identity, "source_region_bbox": deepcopy(measured),
                "transmitted_view_sha256": view["sha256"], "transmitted_bbox": deepcopy(view["bbox"]),
                "relationship": "measured_region_covered_by_transmitted_view",
                "region_crop_transmitted": any(source.get("region_id") == identity and source["ref"] == view["ref"]
                    and source.get("bbox") == measured for source in sources.values())})
            mapped.add(identity)
    return {"version": EVIDENCE_REFERENCE_VERSION, "pdf_page_number": number,
        "native_region_ids": native, "transmitted_views": views,
        "original_pdf_reference": f"original_pdf:page:{number}" if kinds.get("original_pdf") else None,
        "retained_reference_aliases": sorted(aliases, key=lambda a: a["raw_reference"]),
        "scope": "References identify supplied evidence; they do not establish source fidelity."}


def resolve_source_evidence(references, allowlist):
    """Conservatively resolve citations, preserving raw and normalized lineage.

    Ranges must be wholly present native N IDs, ascending, equal-width, and at
    most MAX_NATIVE_RANGE entries. Unknown references are rejected independently;
    recognized citations remain available as evidence for a draft proposal.
    """
    native = set(allowlist["native_region_ids"])
    direct = native | {v["ref"] for v in allowlist["transmitted_views"]}
    if allowlist.get("original_pdf_reference"):
        direct.add(allowlist["original_pdf_reference"])
    aliases = {a["raw_reference"]: a for a in allowlist["retained_reference_aliases"]}
    if len(aliases) != len(allowlist["retained_reference_aliases"]):
        raise ValueError("Evidence aliases are ambiguous")
    normalized, resolutions, rejected = [], [], []
    for reference in references:
        mapped = []
        provenance = {"raw_reference": reference}
        if isinstance(reference, str) and reference in direct:
            mapped = [reference]
            provenance["method"] = "exact_transmitted_reference"
        elif isinstance(reference, str) and reference in aliases:
            alias = aliases[reference]
            mapped = [alias["normalized_reference"]]
            provenance.update(method=("measured_source_region_covering_view" if
                alias.get("relationship") == "measured_region_covered_by_transmitted_view" else
                "retained_region_covering_view"), alias=deepcopy(alias))
        else:
            match = _NATIVE_RANGE.fullmatch(reference) if isinstance(reference, str) else None
            if match:
                start, end = match.groups()
                low, high = int(start[1:]), int(end[1:])
                count = high - low + 1
                if len(start) == len(end) and 0 < count <= MAX_NATIVE_RANGE:
                    members = [f"N{n:0{len(start) - 1}d}" for n in range(low, high + 1)]
                    if all(member in native for member in members):
                        mapped = members
                        provenance["method"] = "expanded_known_native_range"
            if not mapped:
                rejected.append({"raw_reference": reference,
                    "reason": "Unavailable, ambiguous, malformed, or not wholly transmitted evidence"})
                continue
        provenance["normalized_references"] = mapped
        resolutions.append(provenance)
        normalized.extend(mapped)
    return {"version": EVIDENCE_REFERENCE_VERSION, "pdf_page_number": allowlist["pdf_page_number"],
        "raw_references": deepcopy(references), "normalized_references": list(dict.fromkeys(normalized)),
        "resolutions": resolutions, "rejected_references": rejected,
        "status": "resolved" if references and not rejected else "rejected" if rejected else "empty",
        "fidelity_established": False}
