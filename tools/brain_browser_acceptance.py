"""Exercise the real Brain viewer with Chromium and an isolated encrypted profile."""
import argparse
import json
from contextlib import closing
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def exercise(browser, address, count, fixture_objective):
    from playwright.sync_api import expect

    page = browser.new_page()
    page.set_default_timeout(30000)
    expect.set_options(timeout=30000)
    errors = []
    def page_error(exc):
        errors.append(str(exc))
        print("Browser error:", exc, flush=True)
    page.on("pageerror", page_error)
    page.goto(address + "/#/personalize")
    marker="Imported synthetic compass preference"
    page.get_by_label("ChatGPT or Claude export").set_input_files({
        "name":"conversations.json","mimeType":"application/json",
        "buffer":json.dumps([{"uuid":"browser-import","chat_messages":[
            {"uuid":"unique","sender":"human","text":marker,"created_at":"2020-01-01"}]}]).encode()})
    page.get_by_text("Use user-authored history to personalize workflow and response style").click()
    page.get_by_role("button",name="Import into PODA",exact=True).click()
    page.get_by_role("button",name="Import locally",exact=True).click()
    expect(page.get_by_text("Processed 1 conversations.",exact=False)).to_be_visible(timeout=30000)
    page.get_by_role("button",name="Open Brain",exact=True).click()
    expect(page.locator("#rendererBadge")).to_contain_text("VOLUMETRIC CLOUDS")
    views = {
        "brainTimeline": "select",
        "brainObjectives": "p",
        "brainLearning": "button.btn-primary",
        "brainRegions": "button.btn-primary",
        "brainTraining": "[aria-label='Dataset split']",
        "brainNeural": "[aria-label='Base model']",
        "brainExperiments": "input",
    }
    dialog = page.locator("dialog[open]")
    page.locator("#brainTimeline").click()
    from poda_app.imports.service import identity
    dialog.get_by_label("Provenance stream").select_option("import-" + identity("claude", "browser-import"))
    expect(dialog).to_contain_text(marker)
    dialog.get_by_role("button",name="Close",exact=True).click()
    page.locator("#memorySearchInput").fill(marker)
    expect(page.locator("#memorySearchResults")).to_contain_text(marker)
    for button, content in views.items():
        page.locator("#" + button).click()
        expect(dialog.locator(content).first).to_be_visible()
        expect(dialog.locator(".notice-danger")).to_have_count(0)
        dialog.get_by_role("button", name="Close", exact=True).click()

    # Inspect and change a real objective through the actual UI. No grants
    # or external effects are created by these transitions.
    page.locator("#brainObjectives").click()
    expect(dialog).to_contain_text(fixture_objective)
    dialog.get_by_role("button", name="paused", exact=True).click()
    page.get_by_role("button", name="Confirm", exact=True).click()
    expect(dialog).to_contain_text("paused · " + fixture_objective)
    dialog.get_by_role("button", name="active", exact=True).click()
    page.get_by_role("button", name="Confirm", exact=True).click()
    expect(dialog).to_contain_text("active · " + fixture_objective)
    dialog.get_by_role("button", name="Close", exact=True).click()

    def draft(marker):
        page.locator("#addMemoryNode").click()
        dialog.locator("textarea").fill(marker)
        dialog.get_by_role("button", name="Save", exact=True).click()
        expect(page.locator("#commitMemoryChanges")).to_be_enabled()
        assert count(marker) == 0

    draft("Disposable draft memory")
    page.locator("#discardDraft").click()
    dialog.get_by_role("button", name="Discard draft", exact=True).click()
    expect(page.locator("#commitMemoryChanges")).to_be_disabled()
    assert count("Disposable draft memory") == 0
    draft("Persistent synthetic memory")
    with page.expect_response(lambda response: response.url.endswith("/memory/transaction/commit")) as saved:
        page.locator("#commitMemoryChanges").click()
    assert saved.value.ok, saved.value.text()
    expect(page.locator("#memoryDraftStatus")).to_have_attribute("data-mode", "clean")
    assert count("Persistent synthetic memory") == 1
    page.reload()
    page.locator("#memorySearchInput").fill("Persistent synthetic memory")
    expect(page.locator("#memorySearchResults")).to_contain_text("Persistent synthetic memory")
    assert count("Disposable draft memory") == 0
    page.locator("#memorySearchResults").get_by_role("option").filter(has_text="Persistent synthetic memory").click()
    page.get_by_role("button", name="Association weights & revisions").click()
    weight = dialog.get_by_label("Association weight").first
    expect(weight).to_be_enabled()
    original = weight.input_value()
    edited = "0.31" if original != "0.31" else "0.63"
    weight.fill(edited)
    dialog.get_by_role("button", name="Discard", exact=True).first.click()
    expect(weight).to_have_value(original)
    weight.fill(edited)
    with page.expect_response(lambda r: "/brain/associations/" in r.url and r.url.endswith("/commit")) as changed:
        dialog.get_by_role("button", name="Commit weight", exact=True).first.click()
    assert changed.value.ok
    expect(weight).to_have_value(edited)
    dialog.get_by_role("button", name="Revisions", exact=True).first.click()
    with page.expect_response(lambda r: "/brain/associations/revisions/" in r.url and r.url.endswith("/rollback")) as reversed_edit:
        dialog.get_by_role("button", name="Rollback", exact=True).first.click()
    assert reversed_edit.value.ok
    expect(weight).to_have_value(original)
    dialog.get_by_role("button", name="Close", exact=True).click()
    assert not errors, errors
    print(f"{len(views)} live views, objective pause/resume, weight discard/commit/rollback and graph reload passed", flush=True)


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", help="Use an installed Chromium executable")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as root, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        os.environ.update(PODA_DATA_DIR=root + "/profile", PODA_BACKUP_DIR=root + "/backups",
                          PODA_PORT=str(port), PODA_DB_ENCRYPTION="required", PODA_DB_KEY_HEX=os.urandom(32).hex())
        sys.path.insert(0, str(ROOT))
        from poda_app.runtime.db import connect

        def count(marker):
            with closing(connect()) as conn:
                return conn.execute("SELECT count(*) FROM memory_nodes WHERE title=?", (marker,)).fetchone()[0]

        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "poda_app.main:app", "--fd", str(listener.fileno())],
                                cwd=ROOT, pass_fds=(listener.fileno(),))
        try:
            deadline = time.monotonic() + 45
            while True:
                try:
                    with urlopen(address + "/", timeout=1):
                        break
                except OSError:
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise
                    time.sleep(.1)
            from poda_app.memory import store
            from poda_app.brain import objectives
            objective = "Synthetic browser objective"
            store.save_message("user", objective, session_id="browser-objective", defer_memory=False)
            # The native save function returns the retained message identity.
            with closing(connect()) as conn, conn:
                event_id = conn.execute("SELECT id FROM brain_events WHERE stream_id='session:browser-objective' AND role='user'").fetchone()[0]
                assert objectives.begin(conn, event_id, "browser-objective")
            with sync_playwright() as runner:
                browser = runner.chromium.launch(executable_path=args.chromium, args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
                try:
                    exercise(browser, address, count, objective)
                finally:
                    browser.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()
