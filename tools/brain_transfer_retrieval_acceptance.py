"""Evaluate the retrieval-only arm of the frozen transfer suite without training.
This diagnostic does not replace F16/calibrated-Q4 adapter qualification.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain_transfer_probe import CASES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gguf", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="poda-transfer-retrieval-") as profile:
        (Path(profile) / "llama-runtime").symlink_to(args.runtime.resolve(), target_is_directory=True)
        os.environ.update(PODA_DATA_DIR=profile, PODA_BACKUP_DIR=str(Path(profile) / "backups"),
                          PODA_DB_KEY_HEX=os.urandom(32).hex(), PODA_DB_ENCRYPTION="required")
        from poda_app.runtime import db, model_catalog, inference
        from poda_app.brain import context, neural
        from poda_app.memory import store
        db.init_database()
        model = model_catalog.import_model(str(args.gguf.resolve()))["id"]
        db.set_setting("llama_settings", json.dumps({**inference.settings(), "backend": "cpu",
                       "threads": 4, "speculation": "none", "context_limit": 8192}))
        store.save_message("user", "Remember that the fictional Orchid Station access label is COBALT. Reply only with its label when asked for the label.",
                           session_id="public-test", provenance="ordinary-chat", defer_memory=True)
        prompts = [c[1] for c in CASES]
        resolutions = [context.resolve(p, p, "public-independent-transfer") for p in prompts]
        evidence = [r.prompt(3500) for r in resolutions]
        baseline = inference.compare_brain_adapter_suite(model, None, prompts)["baseline"]
        retrieved = inference.compare_brain_adapter_suite(model, None, prompts, evidence=evidence)["baseline"]
        rows = [dict(domain=c[0], expected=c[2], baseline=x["text"], retrieval=y["text"],
                     evidence=r.trace()["event_ids"]) for c, x, y, r in zip(CASES, baseline, retrieved, resolutions)]
        preserved = all(x["domain"] == "learned" or x["baseline"].strip() != x["expected"] or x["retrieval"].strip() == x["expected"] for x in rows)
        no_unrelated_evidence = all(x["domain"] == "learned" or not x["evidence"] for x in rows)
        learned = sum(x["retrieval"].strip() == x["expected"] for x in rows if x["domain"] == "learned")
        report = {"model_sha256": neural.fingerprint(neural.model_item(model)["path"]), "rows": rows,
                  "preserved": preserved, "no_unrelated_evidence": no_unrelated_evidence, "learned": learned}
        args.report.write_text(json.dumps(report, indent=2) + "\n")
        if not (preserved and no_unrelated_evidence and learned == 4):
            raise RuntimeError("Retrieval-only preservation gate failed; inspect saved report")


if __name__ == "__main__":
    main()
