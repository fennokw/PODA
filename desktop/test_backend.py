"""Test the desktop handshake using a real isolated backend process."""
import json
import os
import signal
import subprocess
import sys
import time

import httpx
import pytest

from pathlib import Path

BACKEND = Path(os.environ.get("PODA_TEST_BACKEND", Path(__file__).parent / ".backend")).resolve()


def test_packaged_llama_cpp_runs():
    name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    binary = next((BACKEND / "llama-runtime").rglob(name))
    version = subprocess.run([str(binary), "--version"], cwd=binary.parent, check=True,
                             capture_output=True, text=True, timeout=15)
    assert "12247" in version.stdout + version.stderr



def test_desktop_requires_token_and_local_session(tmp_path):
    assert not (BACKEND / "poda_app" / "server.py").exists()
    assert (BACKEND / "poda_app" / "main.py").is_file()
    preset = BACKEND / "poda_app" / "connectors" / "notion" / "bestnds-v1.json"
    assert json.loads(preset.read_text(encoding="utf-8"))["mapping"]["date"] == "Date"
    env = dict(os.environ, PODA_DATA_DIR=str(tmp_path), PODA_BACKUP_DIR=str(tmp_path / "backups"),
               PODA_DB_ENCRYPTION="off", PODA_DESKTOP_TOKEN="synthetic-local-token")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    log_path = tmp_path / "test-server.log"
    with log_path.open("w+") as log:
        child = subprocess.Popen([sys.executable, str(BACKEND / "desktop_backend.py")], env=env, stdin=subprocess.PIPE, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 20
            line = ""
            while time.monotonic() < deadline and child.poll() is None:
                line = next((s for s in log_path.read_text().splitlines() if s.startswith("PODA_DESKTOP ")), "")
                if line:
                    break
                time.sleep(.05)
            assert line, log_path.read_text()
            port = json.loads(line.removeprefix("PODA_DESKTOP "))["port"]
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=1) as http:
                while time.monotonic() < deadline:
                    try:
                        assert http.get("/").status_code == 401
                        break
                    except httpx.RequestError:
                        time.sleep(.05)
                else:
                    pytest.fail(log_path.read_text())
                http.headers["X-PODA-Desktop"] = env["PODA_DESKTOP_TOKEN"]
                assert http.get("/system/build").json()["port"] == port
                assert http.get("/memory").status_code == 401
                page = http.get("/")
                assert page.status_code == 200
                for asset in ("project-manager.js", "project-manager.css", "chat-commands.js", "chat-commands.css", "learning.js"):
                    assert f"/static/{asset}" in page.text
                    assert http.get(f"/static/{asset}").status_code == 200
                assert http.get("/project-manager/chat-commands").json()["task_name"] is None
                assert any(item["name"] == "github" for item in http.get("/chat/plugins").json()["plugins"])
                opened = http.post("/chat/work")
                session = opened.json()["session_id"]
                assert http.patch(f"/chat/session/{session}/title", json={"title": "Homework"}).json()["title"] == "Homework"
                assert http.get(f"/chat/session/{session}/header").json()["title"] == "Homework"
                assert http.get(f"/chat/session/{session}/messages").json()["work_discussion"]
                assert http.get("/connections/github").json()["repo"] == ""
                assert http.get("/connections/web").json() == {"enabled": False, "search": False, "automatic": True, "provider": "free", "searxng_port": "8888"}
                preset_response = http.post("/notion/mapping/bestnds", json={})
                assert preset_response.status_code == 400
                assert "No Notion data source" in preset_response.json()["detail"]["message"]
                assert http.get("/memory").status_code == 200
                assert http.get("/memory", headers={"Origin": "https://example.test"}).status_code == 403
            child.stdin.close()
            assert child.wait(timeout=12) == 0, log_path.read_text()
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=12)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)


@pytest.mark.parametrize("shutdown", [
    "normal",
    pytest.param("force-quit", marks=pytest.mark.skipif(os.name == "nt", reason="Uses POSIX process signals.")),
    pytest.param("frozen-supervisor", marks=pytest.mark.skipif(os.name == "nt", reason="Uses POSIX process signals.")),
])
def test_relaunch_waits_for_profile_and_keeps_grant(tmp_path, shutdown):
    from contextlib import ExitStack

    env = dict(os.environ, PODA_DATA_DIR=str(tmp_path / "profile"), PODA_DB_ENCRYPTION="required",
               PODA_DB_KEY_HEX="1" * 64,
               PODA_DESKTOP_TOKEN="synthetic-local-token")
    folder = tmp_path / "example-grant"
    folder.mkdir()

    with ExitStack() as cleanup:
        def start(label, simulate_electron=False):
            logfile = tmp_path / f"{label}.log"
            args = [sys.executable, str(BACKEND / "desktop_backend.py")]
            if simulate_electron:
                # The launcher owns the input pipe, like Electron. Kill only it.
                args = [sys.executable, "-c", """
import os, subprocess, sys
env = dict(os.environ, PODA_DESKTOP_PARENT_PID=str(os.getpid()))
with subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE, env=env) as child:
    print(f"TEST_SUPERVISOR {child.pid}", flush=True)
    sys.exit(child.wait())
""", *args]
            with logfile.open("w", encoding="utf-8") as log:
                child = subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=log, stderr=log)

            def stop():
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
            cleanup.callback(stop)
            return child, logfile

        def connect(child, logfile):
            deadline = time.monotonic() + 30
            while child.poll() is None and time.monotonic() < deadline:
                handshake = next((line for line in logfile.read_text(encoding="utf-8", errors="replace").splitlines()
                                  if line.startswith("PODA_DESKTOP ")), None)
                if handshake:
                    ready = json.loads(handshake.removeprefix("PODA_DESKTOP "))
                    port = ready["port"]
                    http = httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=1,
                                        headers={"X-PODA-Desktop": env["PODA_DESKTOP_TOKEN"]})
                    cleanup.callback(http.close)
                    try:
                        if http.get("/").status_code == 200:
                            return http, ready["pid"]
                    except httpx.RequestError:
                        pass
                    http.close()
                time.sleep(0.05)
            pytest.fail(logfile.read_text(encoding="utf-8", errors="replace"))

        first, first_log = start("first", simulate_electron=shutdown != "normal")
        http, backend_pid = connect(first, first_log)
        assert http.post("/agent/grants", json={"root_path": str(folder), "mode": "read"}).status_code == 200
        second, second_log = start("second")
        time.sleep(2)
        assert second.poll() is None
        assert "PODA_DESKTOP " not in second_log.read_text(encoding="utf-8", errors="replace")
        if shutdown != "normal":
            os.kill(backend_pid, signal.SIGSTOP)
            if shutdown == "frozen-supervisor":
                supervisor = int(next(line.split()[1] for line in first_log.read_text().splitlines()
                                      if line.startswith("TEST_SUPERVISOR ")))
                os.kill(supervisor, signal.SIGSTOP)
                cleanup.callback(os.kill, supervisor, signal.SIGCONT)
                # The competing live profile owner must not be killed even if unresponsive.
                owner_record = json.loads((tmp_path / "profile" / ".server.lock").read_text())
                assert owner_record["owner"]["pid"] == first.pid
                assert owner_record["backend"]["pid"] == backend_pid
                # Give the new launch time to attempt recovery while the original owner is alive.
                time.sleep(10)
                assert second.poll() is None
                assert "PODA_DESKTOP " not in second_log.read_text(encoding="utf-8", errors="replace")
            first.kill()
            first.wait(timeout=5)
        else:
            first.stdin.close()
            assert first.wait(timeout=15) == 0
        http, _ = connect(second, second_log)
        if shutdown == "force-quit":
            first_output = first_log.read_text(encoding="utf-8", errors="replace")
            second_output = second_log.read_text(encoding="utf-8", errors="replace")
            assert ("stopped an unresponsive local backend" in first_output
                    or "recovered an abandoned desktop backend" in second_output)
        elif shutdown == "frozen-supervisor":
            assert "recovered an abandoned desktop backend" in second_log.read_text(encoding="utf-8", errors="replace")
        assert any(item["root_path"] == str(folder.resolve()) for item in http.get("/agent/grants").json()["grants"])
        second.stdin.close()
        assert second.wait(timeout=15) == 0
