"""Bounded code execution inside execute-enabled grants. Real exit codes, captured output, scrubbed environment."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from . import grants, sandbox
from ..brain import provider_dispatch
from ..brain.provider_dispatch import local_handler

MAX_TIMEOUT = 120
MAX_OUTPUT = 64 * 1024


def _ok(result: Any, verification: str) -> dict[str, Any]:
    return {"ok": True, "result": result, "error": None, "verification": verification}


def _fail(error: str, verification: str = "nothing executed") -> dict[str, Any]:
    return {"ok": False, "result": None, "error": error, "verification": verification}


def _python_for(cwd: Path) -> str:
    relative = Path("Scripts/python.exe") if os.name == "nt" else Path("bin/python")
    for candidate in (cwd / ".venv" / relative, cwd / "venv" / relative):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def _scrubbed_env(cwd: Path) -> dict[str, str]:
    if os.name == "nt":
        system = os.environ.get("SystemRoot", r"C:\Windows")
        temp = str(cwd / ".poda-exec-tmp")
        return {"SYSTEMROOT": system, "WINDIR": system, "PATH": str(Path(system) / "System32"),
                "TEMP": temp, "TMP": temp, "HOME": str(cwd), "USERPROFILE": str(cwd),
                "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "PYTHONNOUSERSITE": "1"}
    return {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(cwd), "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8", "PYTHONNOUSERSITE": "1", "TMPDIR": str(cwd / ".poda-exec-tmp")}


def _process_matches(parent,cmd,cwd,timeout):
    name,args=parent["tool"],parent["args"]
    if name in {"repository_worktree","repository_git_state"}:
        repo,g=grants.resolve(args["root"],"execute")
        if cwd!=Path(g["root_path"]) or timeout!=35:return False
        prefix=["git","--no-optional-locks","-c","core.fsmonitor=false","-c","core.hooksPath="+os.devnull,"-C"]
        if cmd[:len(prefix)]!=prefix:return False
        location=Path(cmd[len(prefix)])
        tail=cmd[len(prefix)+1:]
        if name=="repository_git_state":
            return location==repo and tail in [["rev-parse","--show-toplevel"],["rev-parse","--verify","HEAD"],["status","--porcelain=v1","--untracked-files=normal"],["diff","--no-ext-diff","--no-textconv","HEAD","--"]]
        dest,dg=grants.resolve(args["destination"],"execute")
        if dg["id"]!=g["id"]:return False
        reads=[["rev-parse","--show-toplevel"],["rev-parse","--path-format=absolute","--git-common-dir"],["rev-parse","--verify","HEAD"]]
        if location in {repo,dest} and tail in reads:return True
        return location==repo and tail in [["rev-parse","--verify",args["base_sha"]+"^{commit}"],["worktree","add","--detach","--",str(dest),args["base_sha"]]]
    if name not in {"run_python","run_tests","run_npm_script"}:return False
    root,_=grants.resolve(args["cwd"],"execute")
    if root!=cwd or timeout!=max(1,min(int(args.get("timeout",60 if name=="run_python" else 120)),MAX_TIMEOUT)):return False
    if name=="run_python":
        if args.get("path"):
            path=args["path"]
            script,_=grants.resolve(path if os.path.isabs(os.path.expanduser(path)) else str(root/path),"read")
            expected=[_python_for(root),str(script)]
        else:
            expected=[_python_for(root),"-c",args.get("code")]
        expected.extend([str(a) for a in args.get("args",[])][:32])
    elif name=="run_tests":
        safe=[a for a in (args.get("args") or ["-q"]) if isinstance(a,str) and ".." not in a and not a.startswith("--rootdir") and not os.path.isabs(a)][:16]
        expected=[_python_for(root),"-m","pytest",*safe]
    else:expected=["npm","--offline","run",args["script"]]
    return cmd==expected


def _run(cmd: list[str], cwd: Path, timeout: int) -> dict[str, Any]:
    payload={"command":cmd,"cwd":str(cwd),"timeout":timeout}
    parent=provider_dispatch.HANDLER.get()
    mutating=not parent or parent.get("tool")!="repository_git_state"
    provider_dispatch.claim_local_effect("process:"+provider_dispatch.execution.args_hash(payload),payload,
        lambda p:_process_matches(p,cmd,cwd,timeout),mutating=mutating)
    cleanup = None
    payload = None
    try:
        if sandbox.execution_mode() == "windows_docker_sandbox":
            from .windows_sandbox import prepare
            cmd, cleanup, payload = prepare(cmd, cwd)
            env = _scrubbed_env(cwd)
            # The Docker client needs valid Windows process directories. Its
            # environment is not forwarded to the container.
            env.pop("HOME", None)
            if "USERPROFILE" in os.environ:
                env["USERPROFILE"] = os.environ["USERPROFILE"]
            env["TEMP"] = env["TMP"] = tempfile.gettempdir()
        else:
            scratch = cwd / ".poda-exec-tmp"
            scratch.mkdir(exist_ok=True, mode=0o700)
            cmd = sandbox.wrap(cmd, str(cwd), str(scratch))
            env = _scrubbed_env(cwd)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    started = time.perf_counter()
    try:
        io = {"input": payload} if payload is not None else {"stdin": subprocess.DEVNULL}
        proc = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, timeout=timeout, **io)
    except OSError as exc:
        return _fail(f"Could not start the approved command: {exc}")
    except subprocess.TimeoutExpired as exc:
        stopped = True
        if cleanup:
            try:
                removed = subprocess.run(cleanup, env=env, capture_output=True, timeout=8)
                stopped = removed.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                stopped = False
        out = (exc.stdout or b"")[:MAX_OUTPUT].decode("utf-8", "replace")
        err = (exc.stderr or b"")[:MAX_OUTPUT].decode("utf-8", "replace")
        return {"ok": False, "result": {"command": cmd, "cwd": str(cwd), "exit_code": None, "timed_out": True, "stdout": out, "stderr": err, "wall_s": round(time.perf_counter() - started, 2)},
                "error": f"Timed out after {timeout}s", "verification": f"process killed after {timeout}s" if stopped else "Docker cleanup could not be verified"}
    stdout = proc.stdout[:MAX_OUTPUT].decode("utf-8", "replace")
    stderr = proc.stderr[:MAX_OUTPUT].decode("utf-8", "replace")
    result = {"command": cmd, "cwd": str(cwd), "exit_code": proc.returncode, "timed_out": False, "stdout": stdout, "stderr": stderr,
              "stdout_truncated": len(proc.stdout) > MAX_OUTPUT, "stderr_truncated": len(proc.stderr) > MAX_OUTPUT, "wall_s": round(time.perf_counter() - started, 2)}
    verification = f"real process exit code {proc.returncode} in {result['wall_s']}s; stdout {len(proc.stdout)}B stderr {len(proc.stderr)}B"
    return {"ok": proc.returncode == 0, "result": result, "error": None if proc.returncode == 0 else f"exit code {proc.returncode}", "verification": verification}


@local_handler("run_python")
def run_python(cwd: str, path: str | None = None, code: str | None = None, args: list[str] | None = None, timeout: int = 60) -> dict[str, Any]:
    try:
        workdir, grant = grants.resolve(cwd, "execute")
    except PermissionError as exc:
        return _fail(str(exc))
    if not workdir.is_dir():
        return _fail(f"cwd is not a directory: {workdir}")
    timeout = max(1, min(int(timeout or 60), MAX_TIMEOUT))
    args = [str(a) for a in (args or [])][:32]
    python = _python_for(workdir)
    if path:
        try:
            script, _ = grants.resolve(path if os.path.isabs(os.path.expanduser(path)) else str(workdir / path), "read")
        except PermissionError as exc:
            return _fail(str(exc))
        if not script.is_file():
            return _fail(f"Script not found: {script}")
        if script.suffix.lower() not in {".py",".pyw"}:
            return _fail("run_python accepts Python files only. For a user-specified macOS .command launcher, use the native launcher approval flow.")
        return _run([python, str(script), *args], workdir, timeout)
    if code is not None:
        if len(code) > 200_000:
            return _fail("code exceeds 200 KB")
        return _run([python, "-c", code, *args], workdir, timeout)
    return _fail("Provide either path or code")


@local_handler("run_tests")
def run_tests(cwd: str, args: list[str] | None = None, timeout: int = 120) -> dict[str, Any]:
    try:
        workdir, grant = grants.resolve(cwd, "execute")
    except PermissionError as exc:
        return _fail(str(exc))
    if not workdir.is_dir():
        return _fail(f"cwd is not a directory: {workdir}")
    timeout = max(1, min(int(timeout or 120), MAX_TIMEOUT))
    safe_args = [a for a in (args or ["-q"]) if isinstance(a, str) and ".." not in a and not a.startswith("--rootdir") and not os.path.isabs(a)][:16]
    return _run([_python_for(workdir), "-m", "pytest", *safe_args], workdir, timeout)


@local_handler("run_npm_script")
def run_npm_script(cwd: str, script: str, timeout: int = 120) -> dict[str, Any]:
    """Run one exact existing package script with the normal execution isolation."""
    import json
    import re

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:_-]{0,79}", script):
        return _fail("Choose an exact package.json script such as test, lint, or build.")
    try:
        workdir, _ = grants.resolve(cwd, "execute")
        manifest, _ = grants.resolve(str(workdir / "package.json"), "read")
        if manifest.parent != workdir or manifest.stat().st_size > 500_000:
            return _fail("Choose a normal package.json inside the approved folder.")
        scripts = json.loads(manifest.read_text(encoding="utf-8")).get("scripts", {})
        if not isinstance(scripts, dict) or script not in scripts:
            return _fail("The selected script does not exist in package.json.")
    except (PermissionError, OSError, ValueError, AttributeError) as exc:
        return _fail(str(exc))
    return _run(["npm", "--offline", "run", script], workdir, max(1, min(int(timeout or 120), MAX_TIMEOUT)))
