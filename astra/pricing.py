"""Published global short-context USD estimates. Provider billing remains authoritative."""
from typing import Literal

from .model import LEGACY_ASTRA, MODEL

ModelName = Literal["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"]
Processing = Literal["standard", "fast", "economy", "batch"]

# Uncached input, cached input reads, output per million tokens, Standard.
RATES = {
    MODEL: (8, .40, 40),
    "gpt-6.2-sol": (2, .10, 10),
    "gpt-6.1-terra": (1, .05, 5),
    "gpt-6-luna": (.10, .01, .50),
}


def estimate(model, processing, usage):
    """Count reasoning once (included in output). Unknown usage stays unpriced."""
    incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
    details = usage.get("input_tokens_details") or {}
    cached = details.get("cached_tokens") or 0
    written = details.get("cache_write_tokens") or 0
    if not all(type(n) is int and n >= 0 for n in (incoming, outgoing, cached, written)):
        return None
    if cached + written > incoming or incoming > 272000:
        return None
    # Already submitted batches can still return usage under the old model ID.
    inp, read, out = (8, .40, 40) if model == LEGACY_ASTRA else RATES[model]
    multiplier = {"standard": 1, "fast": 2, "economy": .7, "batch": .5}.get(processing)
    if multiplier is None:
        return None
    cost = ((incoming-cached-written)*inp + cached*read + written*inp*1.25 + outgoing*out)
    return round(cost * multiplier / 1_000_000, 10)


def record(info, usage, *, tier=None, model=None):
    info["tokens"] += usage.get("total_tokens") or 0
    cost = estimate(model or info["model"], tier or info["processing"], usage)
    if cost is None:
        return
    info["usd"] = round((info.get("usd") or 0) + cost, 10)
    info["priced_calls"] = info.get("priced_calls", 0) + 1
    details = usage.get("input_tokens_details") or {}
    for name, value in (("input_tokens", usage["input_tokens"]), ("output_tokens", usage["output_tokens"]),
                        ("cached_tokens", details.get("cached_tokens") or 0),
                        ("cache_write_tokens", details.get("cache_write_tokens") or 0)):
        info[name] = info.get(name, 0) + value
    return cost
