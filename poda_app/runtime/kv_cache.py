"""Conservative KV-cache policy for PODA's pinned llama.cpp server.

Cache precision is independent of GGUF weight precision. Resolve 'auto' before
launch; never pass it as a GGML type or silently change explicit choices.
"""
from __future__ import annotations

import platform
import sys

FLOAT_TYPES = frozenset({"f16", "bf16", "f32"})
# These catalog families use conventional transformer attention. Hybrid,
# recurrent, imported and multimodal architectures remain opt-in.
AUTO_FAMILIES = ("Qwen/Qwen3-", "Qwen/Qwen2.5-Coder-", "bartowski/Llama-3.2-")


def _accelerated(preferences: dict) -> bool:
    """Only automatically quantize on a GPU path; CPU Q8 can slow prefill."""
    if preferences["gpu_layers"] == 0 or preferences["backend"] == "cpu":
        return False
    return preferences["backend"] == "vulkan" or (
        preferences["backend"] == "auto" and sys.platform == "darwin"
        and platform.machine().lower() == "arm64"
    )


def candidates(preferences: dict, item: dict, *, embedding: bool = False) -> list[dict]:
    """Return primary and at most one safe automatic-precision fallback.

    A stable policy across request lengths avoids discarding a warm worker
    just because a shorter request follows a longer one.
    """
    primary = dict(preferences)
    auto_fields = [key for key in ("cache_k", "cache_v") if primary[key] == "auto"]
    known = (
        not embedding and _accelerated(preferences) and not item.get("vision") and not item.get("projector")
        and str(item.get("repository", "")).startswith(AUTO_FAMILIES)
        and preferences["flash_attention"] != "off"
    )
    for key in auto_fields:
        primary[key] = "q8_0" if known else "f16"
    if primary["cache_v"] not in FLOAT_TYPES and primary["flash_attention"] == "auto" and auto_fields:
        primary["flash_attention"] = "on"
    fallback = dict(primary)
    for key in auto_fields:
        fallback[key] = "f16"
    # Restore the caller's Flash Attention choice if automatic quantization
    # required it, but leave it on if an explicit quantized V still needs it.
    if fallback["cache_v"] in FLOAT_TYPES:
        fallback["flash_attention"] = preferences["flash_attention"]
    return [primary, fallback] if primary != fallback else [primary]


def describe(prefs: dict, requested: dict) -> dict:
    return {
        "cache_k": prefs["cache_k"], "cache_v": prefs["cache_v"],
        "flash_attention": prefs["flash_attention"],
        "requested_cache_k": requested["cache_k"], "requested_cache_v": requested["cache_v"],
    }
