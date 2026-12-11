"""Prompt-cache and cost report for one or more workflow run folders.

Every model call in ``<run>/calls/*.md`` records its token usage. This report
adds them up by workflow stage and agent and shows how much input was read
from the provider's prompt cache, how much was written to it, and the cost.

Usage (from the folder that contains ``policy_mapping_v2``):

    policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2.tools.cache_report \\
        policy_mapping_v2/outputs/2026-11-26_21-29-30_gpt-6-luna [more run folders] \\
        [--out report.md]

Prices are USD per million tokens and default to the GPT-6 Luna rates used in the
working paper (input 0.10, cached input 0.01, cache write 0.125, output 0.50).
Change them with --price-input, --price-cached, --price-write and --price-output.

Only the standard library and PyYAML are needed, so the script also runs outside
the workflow's virtual environment.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import re
import sys

import yaml

try:  # Much faster on large call records when libyaml is available.
    _LOADER = yaml.CSafeLoader
except AttributeError:  # pragma: no cover - depends on the PyYAML build
    _LOADER = yaml.SafeLoader

DEFAULT_PRICES = {"input": 0.10, "cached": 0.01, "write": 0.125, "output": 0.50}
_BLOCK = re.compile(r"```yaml\n(.*?)\n```", re.S)
_STAGE_ORDER = ("pdf", "import", "actions", "targets", "evidence", "mapping", "closure", "export")


_KEYS = {"workflow_stage", "agent", "stage", "status", "usage", "network_policy"}
_TOP_LEVEL = re.compile(r"(?m)^(?=[A-Za-z_][\w-]*:)")


def read_call(path: Path) -> dict | None:
    """Return the fields this report needs from one call record, or None if it has none.

    Call records also hold the full provider response, so only the needed top-level
    keys are parsed; the whole block is parsed only if that shortcut fails.
    """
    match = _BLOCK.search(path.read_text(encoding="utf-8", errors="replace"))
    if not match:
        return None
    block = match.group(1)
    wanted = "".join(part for part in _TOP_LEVEL.split(block) if part.split(":", 1)[0] in _KEYS)
    try:
        data = yaml.load(wanted, Loader=_LOADER)
    except yaml.YAMLError:
        data = None
    if not isinstance(data, dict) or "usage" not in data:
        data = yaml.load(block, Loader=_LOADER)
    return data if isinstance(data, dict) else None


def call_usage(call: dict) -> dict:
    """Normalise the usage block: fresh input, cached input, cache write and output tokens."""
    usage = call.get("usage") or {}
    raw = usage.get("raw_usage") or {}
    details = raw.get("input_tokens_details") or {}
    total_input = int(usage.get("input_tokens") or raw.get("input_tokens") or 0)
    cached = int(usage.get("cached_input_tokens") or details.get("cached_tokens") or 0)
    write = int(usage.get("cache_write_tokens") or details.get("cache_write_tokens") or 0)
    output = int(usage.get("output_tokens") or raw.get("output_tokens") or 0)
    fresh = max(0, total_input - cached - write)
    return {"input": total_input, "fresh": fresh, "cached": cached, "write": write, "output": output}


def cost(row: dict, prices: dict) -> float:
    return (row["fresh"] * prices["input"] + row["cached"] * prices["cached"]
            + row["write"] * prices["write"] + row["output"] * prices["output"]) / 1_000_000


def summarise(run_dir: Path) -> dict:
    """Totals per (workflow stage, agent) for one run folder."""
    calls_dir = run_dir / "calls"
    if not calls_dir.is_dir():
        raise FileNotFoundError(f"No calls folder in {run_dir}")
    groups = defaultdict(lambda: defaultdict(float))
    for path in sorted(calls_dir.glob("*.md")):
        if re.search(r" \d+\.md$", path.name):  # iCloud conflict copies such as "… 2.md"
            continue
        call = read_call(path)
        if call is None:
            continue
        key = (str(call.get("workflow_stage") or "other"), str(call.get("agent") or call.get("stage") or "other"))
        row = groups[key]
        row["calls"] += 1
        if call.get("status") != "succeeded":
            row["failed"] += 1
        for name, value in call_usage(call).items():
            row[name] += value
        warm = (call.get("network_policy") or {}).get("prompt_cache_warmup")
        if warm:
            row["warmup_" + warm] += 1
    return {key: dict(value) for key, value in groups.items()}


def _sort_key(key):
    stage, agent = key
    return (_STAGE_ORDER.index(stage) if stage in _STAGE_ORDER else len(_STAGE_ORDER), stage, agent)


def _pct(part, whole):
    return f"{100 * part / whole:.0f}%" if whole else "–"


def _millions(value):
    return f"{value / 1_000_000:.2f}M"


def report(run_dirs, prices=DEFAULT_PRICES) -> str:
    lines = ["# Prompt-cache and cost report", "",
             "Prices (USD per million tokens): input {input}, cached input {cached}, cache write {write}, "
             "output {output}.".format(**prices), "",
             "*From cache* is the share of input read from the provider's prompt cache. "
             "*Written* is the share written to it (charged above the normal input price). "
             "The rest was ordinary input.", ""]
    overview = []
    for run_dir in run_dirs:
        run_dir = Path(run_dir)
        groups = summarise(run_dir)
        lines += [f"## {run_dir.name}", "",
                  "| Stage | Agent | Calls | Input tokens | From cache | Written | Output tokens | Cost (USD) |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"]
        total = defaultdict(float)
        for key in sorted(groups, key=_sort_key):
            row = groups[key]
            for name, value in row.items():
                total[name] += value
            failed = f" ({int(row['failed'])} failed)" if row.get("failed") else ""
            lines.append(f"| {key[0]} | {key[1]} | {int(row['calls'])}{failed} | {_millions(row['input'])} | "
                         f"{_pct(row['cached'], row['input'])} | {_pct(row['write'], row['input'])} | "
                         f"{_millions(row['output'])} | {cost(row, prices):.2f} |")
        lines.append(f"| **Total** | | **{int(total['calls'])}** | **{_millions(total['input'])}** | "
                     f"**{_pct(total['cached'], total['input'])}** | **{_pct(total['write'], total['input'])}** | "
                     f"**{_millions(total['output'])}** | **{cost(total, prices):.2f}** |")
        warm = {name.removeprefix("warmup_"): int(value) for name, value in total.items() if name.startswith("warmup_")}
        if warm:
            lines += ["", "Warm-up gate (prompt-cache-v1): " + ", ".join(f"{k} {v}" for k, v in sorted(warm.items()))]
        lines.append("")
        mapping = defaultdict(float)
        for (stage, _), row in groups.items():
            if stage == "mapping":
                for name, value in row.items():
                    mapping[name] += value
        overview.append((run_dir.name, total, mapping))
    if len(overview) > 1:
        lines += ["## Comparison", "",
                  "| Run | Calls | From cache | Cost (USD) | Stage 6 from cache | Stage 6 cost (USD) |",
                  "|---|---:|---:|---:|---:|---:|"]
        for name, total, mapping in overview:
            lines.append(f"| {name} | {int(total['calls'])} | {_pct(total['cached'], total['input'])} | "
                         f"{cost(total, prices):.2f} | {_pct(mapping['cached'], mapping['input'])} | "
                         f"{cost(mapping, prices):.2f} |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("runs", nargs="+", type=Path, help="Run folders (each containing calls/)")
    parser.add_argument("--out", type=Path, help="Also write the report to this Markdown file")
    for name, default in DEFAULT_PRICES.items():
        parser.add_argument(f"--price-{name}", type=float, default=default,
                            help=f"USD per million {name} tokens (default {default})")
    args = parser.parse_args(argv)
    prices = {name: getattr(args, f"price_{name}") for name in DEFAULT_PRICES}
    text = report(args.runs, prices)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")


if __name__ == "__main__":
    main()
