"""Exercise real GGUF inspection, reversible numerical edit and rollback in Chromium.

Use a disposable public text GGUF containing a supported F32/F16 tensor.
The original model is copied to a fresh encrypted profile, never modified.
No external accounts or network inference are needed.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def exercise(browser, address, model, original, tensor, delta):
    from playwright.sync_api import expect
    page = browser.new_page()
    page.set_default_timeout(90_000)
    expect.set_options(timeout=90_000)
    page.goto(address + "/memory-viewer")
    dialog = page.locator("dialog[open]")
    page.locator("#brainNeural").click()
    dialog.get_by_label("Base model").select_option(model)
    with page.expect_response(lambda r: "/brain/neural/inspect?" in r.url) as response:
        dialog.get_by_role("button", name="Inspect actual GGUF").click()
    assert response.value.ok, response.value.text()
    inspected = response.value.json()
    assert inspected["base_sha256"] == original and inspected["tensor_count"] > 0
    expect(dialog).to_contain_text(original)
    dialog.get_by_role("button", name="Close", exact=True).click()
    page.locator("#brainExperiments").click()
    dialog.get_by_label("GGUF base").select_option(model)
    with page.expect_response(lambda r: "/brain/neural/inspect?" in r.url) as response:
        dialog.get_by_role("button", name="Inspect base tensors").click()
    assert response.value.ok
    expect(dialog.get_by_placeholder("Base SHA-256")).to_have_value(original)
    dialog.get_by_placeholder("Exact F32/F16 tensor name").fill(tensor)
    dialog.get_by_label("Flat parameter index").fill("0")
    dialog.get_by_label("Parameter delta").fill(str(delta))
    with page.expect_response(lambda r: r.url.endswith("/brain/patches") and r.request.method == "POST") as response:
        dialog.get_by_role("button", name="Create separate checkpoint").click()
        page.get_by_role("button", name="Create copy", exact=True).click()
    assert response.value.ok, response.value.text()
    patch = response.value.json()
    assert patch["edited_sha256"] != original and patch["actual_delta"] and not patch["automatically_deployed"]
    dialog.get_by_placeholder("Nonsecret comparison prompt").fill("Copy exactly this word: Apple")
    with page.expect_response(lambda r: r.url.endswith("/evaluate") and "/brain/patches/" in r.url, timeout=180_000) as response:
        dialog.get_by_role("button", name="Compare original vs patched").click()
    assert response.value.ok, response.value.text()
    comparison = response.value.json()
    assert comparison["rollback_verified"] and comparison["first_token_distribution_changed"]
    assert not comparison["deployed"]
    with page.expect_response(lambda r: "/brain/patches/" in r.url and r.request.method == "DELETE") as response:
        dialog.get_by_role("button", name="Discard experimental copy").click()
        page.get_by_role("button", name="Discard", exact=True).click()
    assert response.value.ok, response.value.text()
    assert response.value.json()["state"] == "discarded"
    page.close()
    return {"inspected_tensor_count": inspected["tensor_count"], "patch": patch,
            "comparison": comparison, "discarded": True}


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gguf", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True, help="Installed llama-runtime directory")
    parser.add_argument("--chromium", help="Path to an installed Chromium executable")
    parser.add_argument("--tensor", default="output_norm.weight")
    parser.add_argument("--delta", type=float, default=1.0)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="poda-neural-ui-") as p, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        data = Path(p) / "profile"
        data.mkdir(mode=0o700)
        (data / "llama-runtime").symlink_to(args.runtime.resolve(), target_is_directory=True)
        os.environ.update(PODA_DATA_DIR=str(data), PODA_BACKUP_DIR=p + "/backup",
                          PODA_DB_ENCRYPTION="required", PODA_DB_KEY_HEX=os.urandom(32).hex(), PODA_PORT=str(port))
        from poda_app.runtime import db, model_catalog, inference
        from poda_app.brain import neural
        db.init_database()
        model = model_catalog.import_model(str(args.gguf.resolve()))["id"]
        db.set_setting("llama_settings", json.dumps({**inference.settings(), "backend": "cpu",
                       "threads": 4, "speculation": "none", "context_limit": 4096}))
        src = neural.model_item(model)["path"]
        before = neural.fingerprint(src)
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "poda_app.main:app",
                                 "--fd", str(listener.fileno())], cwd=ROOT, pass_fds=(listener.fileno(),))
        try:
            deadline = time.monotonic() + 45
            while True:
                try:
                    with urlopen(address + "/", timeout=1):
                        break
                except OSError:
                    if time.monotonic() > deadline or proc.poll() is not None:
                        raise
                    time.sleep(.1)
            with sync_playwright() as runner:
                browser = runner.chromium.launch(executable_path=args.chromium,
                    args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
                try:
                    result = exercise(browser, address, model, before, args.tensor, args.delta)
                finally:
                    browser.close()
            assert neural.fingerprint(src) == before
            assert not list((data / "brain-checkpoint-experiments").glob("*.gguf"))
            result.update(original_sha_unchanged=True, experimental_copy_removed=True)
            args.report.write_text(json.dumps(result, indent=2) + "\n")
            print("PASS actual browser inspect/patch/evaluate/discard; original unchanged")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()
