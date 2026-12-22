"""Compare cache precision and exact-prefix reuse on an installed local model.

Run in a separate process with PODA desktop stopped; reads the installed model
and runtime, does not write settings, prompts, cache files or chat history.
Uses synthetic text only. A quality probe is not a full accuracy evaluation.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from poda_app.runtime import inference, model_catalog


def measure(worker, messages, max_tokens, reuse):
    payload = inference._payload(messages, worker.model,
                                 {"num_predict": max_tokens, "temperature": 0,
                                  "seed": 42, "cache_prompt": reuse},
                                 None, False, None, True)
    count = inference._count_prompt(worker, payload)
    if count is None or count + max_tokens + 128 > worker.context:
        raise ValueError("Synthetic prompt does not fit; reduce --lines or increase --context.")
    started = time.perf_counter()
    first = None
    content = []
    metrics = {}
    for event in inference._complete_sync(payload, worker, 600):
        chunk = event.get("message", {}).get("content", "")
        if chunk:
            if first is None:
                first = time.perf_counter()
            content.append(chunk)
        metrics.update({k: v for k, v in event.items() if k != "message" and v})
    decoded = "".join(content).strip()
    output = metrics.get("eval_count", 0)
    ns = metrics.get("eval_duration", 0)
    return {
        "requested_prompt_tokens": count, "cached_prompt_tokens": metrics.get("cached_prompt_tokens", 0),
        "evaluated_prompt_tokens": metrics.get("prompt_eval_count", 0),
        "prompt_ms": metrics.get("prompt_eval_duration", 0) / 1e6,
        "first_token_ms": round((first - started) * 1000, 1) if first else None,
        "total_ms": round((time.perf_counter() - started) * 1000, 1),
        "decode_tokens_per_second": round(output * 1e9 / ns, 2) if ns else None,
        "output_tokens": output, "answer": decoded, "exact_match": decoded == "ORBIT-7391",
        "finish_reason": metrics.get("done_reason"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--context", type=int, default=8192)
    parser.add_argument("--lines", type=int, default=230)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--precisions", nargs="+", choices=["f16", "q8_0", "q4_0", "auto"],
                        default=["f16", "q8_0", "auto"])
    args = parser.parse_args()
    if args.lines < 4 or args.repeats < 1 or not 2048 <= args.context <= 131072:
        parser.error("Use at least four lines, one repeat, and a context between 2048 and 131072.")
    item = model_catalog.installed(args.model)
    if not item or item.get("role") == "embedding" or item.get("vision"):
        parser.error("Choose an installed text GGUF.")
    # Identical prompt prefix and decoding for each precision. The warm request
    # changes just the final instruction, exercising prefix (not answer) reuse.
    lines = [f"Inventory label {i:04d}: ordinary reference record, not a selected item."
             for i in range(args.lines)]
    lines[args.lines // 2] = "Selected inventory code: ORBIT-7391."
    system = {"role": "system", "content": "Return only the selected inventory code, with no additional text.\n" + "\n".join(lines)}
    original = [system, {"role": "user", "content": "What is the selected inventory code?"}]
    warm = [system, {"role": "user", "content": "Return the selected inventory code exactly."}]
    prefs = inference.settings()
    output = []
    try:
        for precision in args.precisions:
            settings = {**prefs, "cache_k": precision, "cache_v": precision,
                        "flash_attention": "on", "speculation": "none",
                        "context_limit": args.context}
            with patch.object(inference, "settings", return_value=settings):
                inference._chat.stop()
                start = time.perf_counter()
                try:
                    with inference._chat.lease(args.model, args.context) as worker:
                        load_ms = round((time.perf_counter() - start) * 1000, 1)
                        runs = []
                        for _ in range(args.repeats):
                            # Prime with reuse enabled after a forced cold run.
                            cold = measure(worker, original, 32, False)
                            # Warm the exact original prefix regardless of the
                            # engine's handling of cache_prompt=false.
                            prime = measure(worker, original, 32, True)
                            hot = measure(worker, warm, 32, True)
                            runs.append({"cold": cold, "prime": prime, "warm": hot})
                        output.append({"requested": precision, "effective": worker.cache,
                                       "context": worker.context, "load_ms": load_ms, "runs": runs})
                except (inference.InferenceError, ValueError) as exc:
                    output.append({"requested": precision, "error": str(exc)})
    finally:
        inference.shutdown()
    print(json.dumps({"model": args.model, "runtime": inference.llama_install.RELEASE,
                      "note": "Synthetic needle only; no peak memory or broad quality claim.", "results": output}, indent=2))


if __name__ == "__main__":
    main()
