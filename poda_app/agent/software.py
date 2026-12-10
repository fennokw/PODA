"""Software skills: drive other programs through CLI-Anything harnesses under PODA's grant + receipt model.

Harness = a pip-installable Click CLI (`cli-anything-<name>`) with `--json` output and a SKILL.md that tells an agent
how to use it. PODA discovers harnesses from local checkouts of the CLI-Anything repo, installs them into a dedicated
venv (never its own), and runs them only when the user enabled that harness. Read-only subcommands run immediately;
mutating ones need per-harness `allow_mutating` plus explicit approval (proposal flow / approve flag).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from ..runtime import config
from ..security import egress
from ..runtime.db import connect, now_iso, rows, one, get_setting, set_setting
from . import receipts, grants
from ..brain import provider_dispatch

DEFAULT_REPO_PATHS = ["~/Downloads/CLI-Anything-main"]
SOFTWARE_VENV = config.DATA_DIR / "software-venv"
OFFICIAL_CATALOG = config.DATA_DIR / "addons" / "catalog"
_CATALOG_REVISION = "34f519533bc175d2fe287ab8316b0dd99bb9cc43"
_CATALOG_RAW = f"https://raw.githubusercontent.com/HKUDS/CLI-Anything/{_CATALOG_REVISION}/"
_CACHE: dict[str, Any] = {"at": 0.0, "catalog": None, "hub": []}
CACHE_TTL = 60.0
MAX_OUTPUT = 64 * 1024
INSTALL_TIMEOUT = 600

READ_ONLY_VERBS = {"list", "ls", "info", "show", "get", "status", "help", "doctor", "search", "preview", "inspect", "describe", "version",
                   "check", "validate", "dry-run", "history", "diff", "cat", "grep", "pwd", "find", "tree", "stat", "probe", "summarize", "analyze",
                   "render-url", "whoami", "ping", "--help", "-h", "--version", "-V"}
MUTATING_VERBS = {"create", "new", "add", "delete", "remove", "rm", "export", "write", "save", "send", "run", "apply", "click", "type", "press",
                  "move", "mv", "rename", "set", "update", "edit", "install", "uninstall", "start", "stop", "kill", "record", "import", "upload",
                  "download", "publish", "deploy", "convert", "render", "build", "open", "close", "launch", "capture", "trash", "assist", "parameterize", "define"}
# Command *groups* (macro, project, session…) are not verbs; the subcommand after them decides: `macro list` is read-only, `macro run` mutates.

PERMISSION_PATTERNS = [
    (re.compile(r"accessibility|not trusted|AXIsProcessTrusted|CGEventTap|assistive", re.I), "MACOS_ACCESSIBILITY_REQUIRED",
     "System Settings → Privacy & Security → Accessibility → enable the app that launched PODA (Terminal)."),
    (re.compile(r"screen recording|CGDisplayStream|screencapture.*(denied|not permitted)|mss\.exception", re.I), "MACOS_SCREEN_RECORDING_REQUIRED",
     "System Settings → Privacy & Security → Screen Recording → enable the app that launched PODA (Terminal)."),
    (re.compile(r"Not authorized to send Apple events|-1743", re.I), "MACOS_AUTOMATION_REQUIRED",
     "System Settings → Privacy & Security → Automation → allow the launching app to control the target application."),
]


# ----------------------------------------------------------------------------------------
# storage
# ----------------------------------------------------------------------------------------

def ensure_tables(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS software_grants (
        name TEXT PRIMARY KEY, enabled INTEGER DEFAULT 1, allow_mutating INTEGER DEFAULT 0, cwd_grant_id TEXT, env_json TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revoked_at TEXT)""")


def repo_paths() -> list[Path]:
    try:
        raw = get_setting("software_repo_paths", "")
    except Exception:  # database not initialized yet (import time)
        raw = ""
    try:
        items = json.loads(raw) if raw else DEFAULT_REPO_PATHS
    except Exception:
        items = DEFAULT_REPO_PATHS
    return [Path(os.path.expanduser(str(p))).resolve() for p in items if str(p).strip()]


def set_repo_paths(paths: list[str]) -> list[str]:
    clean = [str(Path(os.path.expanduser(p)).resolve()) for p in paths if str(p).strip()]
    set_setting("software_repo_paths", json.dumps(clean))
    _CACHE["catalog"] = None
    return clean


def list_grants(include_revoked: bool = False) -> dict[str, dict[str, Any]]:
    try:
        conn = connect()
    except Exception:
        return {}
    try:
        ensure_tables(conn)
        where = "" if include_revoked else "WHERE revoked_at IS NULL"
        out = {}
        for g in rows(conn, f"SELECT * FROM software_grants {where}"):
            try:
                g["env"] = json.loads(g.pop("env_json") or "{}")
            except Exception:
                g["env"] = {}
            out[g["name"]] = g
        return out
    finally:
        conn.close()


def set_grant(name: str, enabled: bool = True, allow_mutating: bool = False, cwd_grant_id: str | None = None, env: dict[str, str] | None = None) -> dict[str, Any]:
    if cwd_grant_id and not any(g["id"] == cwd_grant_id for g in grants.list_grants()):
        raise ValueError("cwd_grant_id does not match an active folder grant")
    env = {str(k): str(v) for k, v in (env or {}).items() if re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", str(k))}
    conn = connect()
    try:
        ensure_tables(conn)
        now = now_iso()
        conn.execute("""INSERT INTO software_grants (name, enabled, allow_mutating, cwd_grant_id, env_json, created_at, updated_at, revoked_at)
                        VALUES (?,?,?,?,?,?,?,NULL) ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled, allow_mutating=excluded.allow_mutating,
                        cwd_grant_id=excluded.cwd_grant_id, env_json=excluded.env_json, updated_at=excluded.updated_at, revoked_at=NULL""",
                     (name, 1 if enabled else 0, 1 if allow_mutating else 0, cwd_grant_id, json.dumps(env), now, now))
        conn.commit()
    finally:
        conn.close()
    _sync_ledger()
    return list_grants().get(name, {})


def revoke_grant(name: str) -> bool:
    conn = connect()
    try:
        ensure_tables(conn)
        cur = conn.execute("UPDATE software_grants SET revoked_at=?, enabled=0, updated_at=? WHERE name=? AND revoked_at IS NULL", (now_iso(), now_iso(), name))
        conn.commit()
        changed = cur.rowcount > 0
    finally:
        conn.close()
    _sync_ledger()
    return changed


def _sync_ledger() -> None:
    try:
        from ..runtime.capability import sync_ledger
        sync_ledger()
    except Exception:
        pass


# ----------------------------------------------------------------------------------------
# discovery
# ----------------------------------------------------------------------------------------

def _venv_python() -> Path:
    return SOFTWARE_VENV / ("Scripts/python.exe" if config.WINDOWS else "bin/python")


def _venv_bin(entry: str) -> Path | None:
    p = _venv_python().parent / (entry + ".exe" if config.WINDOWS and not entry.endswith(".exe") else entry)
    return p if p.exists() else None


def _installed_here(entry: str) -> str | None:
    """An unrelated PATH executable cannot verify a dedicated-venv install."""
    if not entry or Path(entry).name!=entry:return None
    path=_venv_bin(entry)
    if not path or not path.is_file() or not os.access(path,os.X_OK):return None
    if path.resolve().parent!=_venv_python().parent.resolve():return None
    return str(path)


def _which(entry: str) -> str | None:
    found = _venv_bin(entry)
    if found:
        return str(found)
    for base in (Path(sys.executable).parent, config.BASE_DIR / ".venv" / _venv_python().parent.name):
        cand = shutil.which(entry, path=str(base))
        if cand:
            return cand
    return shutil.which(entry)


def _local_harness_dir(repo: Path, entry: dict[str, Any]) -> Path | None:
    candidates = []
    m = re.search(r"subdirectory=([^/&#]+)/agent-harness", entry.get("install_cmd") or "")
    if m:
        candidates.append(m.group(1))
    name = entry.get("name") or ""
    candidates += [name, name.replace("-", "_"), name.replace("_", "-"), name.upper(), name.lower()]
    lowered = {p.name.lower(): p for p in repo.iterdir() if p.is_dir()} if repo.exists() else {}
    for c in candidates:
        d = lowered.get(str(c).lower())
        if d and (d / "agent-harness").is_dir():
            return d / "agent-harness"
    return None


def _skill_excerpt(path: Path | None, lines: int = 60) -> str:
    if not path or not path.exists():
        return ""
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[:lines])
    except Exception:
        return ""


def _parse_registry(repo: Path, filename: str, source: str) -> list[dict[str, Any]]:
    path = repo / filename
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    clis = data.get("clis") if isinstance(data, dict) else data
    if isinstance(clis, dict):
        clis = list(clis.values())
    out = []
    for e in clis or []:
        if not isinstance(e, dict) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}", str(e.get("name") or "")):
            continue
        skill_rel = e.get("skill_md") or ""
        skill_path = (repo / skill_rel) if skill_rel and not skill_rel.startswith(("http", "npx")) else None
        if skill_path and not skill_path.resolve().is_relative_to(repo.resolve()):
            skill_path = None
        harness = _local_harness_dir(repo, e) if source == "cli-anything" else None
        if (skill_path is None or not skill_path.exists()):
            # Registry omits/misnames the skill for some harnesses; fall back to the canonical skills/ dir, then the packaged copy.
            fallbacks = [repo / "skills" / f"cli-anything-{e['name']}" / "SKILL.md", repo / "skills" / f"cli-anything-{str(e['name']).replace('_', '-')}" / "SKILL.md"]
            if harness:
                fallbacks += sorted(harness.glob("cli_anything/*/skills/SKILL.md"))
            skill_path = next((f for f in fallbacks if f.exists()), None)
        entry = e.get("entry_point") or (f"cli-anything-{e['name']}" if source == "cli-anything" else e["name"])
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", str(entry)):
            continue
        install_cmd = e.get("install_cmd") or ""
        remote_skill = None
        if source == "official":
            subdir = re.fullmatch(r"pip install git\+https://github\.com/HKUDS/CLI-Anything\.git#subdirectory=([a-zA-Z0-9_./-]+/agent-harness)", install_cmd)
            if not subdir or ".." in Path(subdir[1]).parts:
                continue
            install_cmd = f"pip install https://codeload.github.com/HKUDS/CLI-Anything/zip/{_CATALOG_REVISION}#subdirectory={subdir[1]}"
            if re.fullmatch(r"skills/[a-zA-Z0-9_-]+/SKILL\.md", skill_rel):
                remote_skill = skill_rel
        exe = _which(entry)
        out.append({
            "name": e["name"], "display_name": e.get("display_name") or e["name"], "description": e.get("description") or "",
            "requires": e.get("requires") or "", "category": e.get("category") or "other", "entry_point": entry,
            "install_cmd": install_cmd, "remote_skill": remote_skill, "homepage": e.get("homepage"), "version": e.get("version"),
            "skill_path": str(skill_path) if skill_path and skill_path.exists() else None, "skill_excerpt": _skill_excerpt(skill_path),
            "local_harness": str(harness) if harness else None, "installed": bool(exe), "executable": exe, "source": source,
            "repo": str(repo), "package_manager": e.get("package_manager") or ("pip" if source == "cli-anything" else None),
        })
    return out


def _cli_hub_entries() -> list[dict[str, Any]]:
    # Even a discovery --list invocation executes an external executable.
    # Do not run third-party CLIs until the expert has explicitly opted in.
    if not external_execution_enabled():
        return []
    hub = shutil.which("cli-hub") or (_venv_bin("cli-hub") and str(_venv_bin("cli-hub")))
    if not hub:
        return []
    try:
        request,effect=provider_dispatch.require_effect("software.discover",mutating=False)
        if not external_execution_enabled() or effect.get("executable")!=str(Path(hub).resolve()):raise PermissionError("Catalog discovery grant changed")
        r = subprocess.run([hub, "list", "--json"], capture_output=True, text=True, timeout=20,env=_scrubbed_env({}),stdin=subprocess.DEVNULL)
        if r.returncode:raise RuntimeError("CLI-Hub discovery failed")
        data = json.loads(r.stdout or "[]")
    except Exception:
        raise
    out = []
    for e in data if isinstance(data, list) else data.get("clis", []):
        if isinstance(e, dict) and e.get("name"):
            entry = e.get("entry_point") or f"cli-anything-{e['name']}"
            out.append({**e, "entry_point": entry, "installed": bool(_which(entry)), "executable": _which(entry), "source": "cli-hub", "skill_excerpt": "", "local_harness": None})
    return out


def catalog(force: bool = False) -> list[dict[str, Any]]:
    if not force and _CACHE["catalog"] is not None and time.time() - _CACHE["at"] < CACHE_TTL:
        return _CACHE["catalog"]
    seen: dict[str, dict[str, Any]] = {}
    for repo in repo_paths():
        for e in _parse_registry(repo, "registry.json", "cli-anything") + _parse_registry(repo, "public_registry.json", "public"):
            seen.setdefault(e["name"], e)
    for e in _parse_registry(OFFICIAL_CATALOG, "registry.json", "official"):
        seen.setdefault(e["name"], e)
    for e in _CACHE.get("hub",[]) if external_execution_enabled() else []:
        seen.setdefault(e["name"], e)
    # Installed harnesses that no registry mentions (e.g. generated locally).
    if SOFTWARE_VENV.exists():
        for p in _venv_python().parent.glob("cli-anything-*.exe" if config.WINDOWS else "cli-anything-*"):
            name = (p.stem if config.WINDOWS else p.name).removeprefix("cli-anything-")
            seen.setdefault(name, {"name": name, "display_name": name, "description": "Locally installed harness (not in any registry)", "requires": "", "category": "local",
                                   "entry_point": p.name, "install_cmd": "", "skill_path": None, "skill_excerpt": "", "local_harness": None, "installed": True, "executable": str(p),
                                   "source": "local-venv", "repo": None, "package_manager": "pip"})
    g = list_grants()
    items = []
    for e in seen.values():
        grant = g.get(e["name"])
        items.append({**e, "enabled": bool(grant and grant["enabled"]), "allow_mutating": bool(grant and grant["allow_mutating"]),
                      "cwd_grant_id": grant.get("cwd_grant_id") if grant else None, "env": grant.get("env") if grant else {}})
    items.sort(key=lambda x: (not x["installed"], x["category"], x["name"]))
    _CACHE.update({"at": time.time(), "catalog": items})
    return items


def refresh_catalog():
    """Only an explicit user refresh may execute CLI-Hub discovery."""
    hub=shutil.which("cli-hub") or (_venv_bin("cli-hub") and str(_venv_bin("cli-hub")))
    if hub and external_execution_enabled():
        request={"command":"list"}
        effect={"executable":str(Path(hub).resolve())}
        with provider_dispatch.dispatch("software.discover","cli-hub",request,effect,direct=True,mutating=False) as rid:
            try:
                _CACHE["hub"]=_cli_hub_entries()
                receipts.close_receipt(rid,"succeeded","Read CLI-Hub catalog entries; no application mutation verified.")
            except Exception as exc:
                receipts.close_receipt(rid,"failed","Catalog discovery failed",error=str(exc))
    return catalog(force=True)


def get(name: str, force: bool = False) -> dict[str, Any] | None:
    return next((e for e in catalog(force) if e["name"] == name), None)


def skill_text(name: str, limit: int = 12 * 1024) -> str:
    e = get(name)
    if not e:
        return ""
    text = ""
    if e.get("skill_path"):
        try:
            text = Path(e["skill_path"]).read_text(encoding="utf-8", errors="replace")
        except Exception:
            text = ""
    # Passive catalog and prompt assembly must never execute an installed program.
    # The explicit software_skill tool may request --help under a cognitive receipt.
    return text[:limit]


def skill_hints(message: str, lines: int = 40) -> str:
    """SKILL.md openers for enabled harnesses whose name appears in the message (for prompt injection by the chat layer)."""
    lower = (message or "").lower()
    out = []
    for e in catalog():
        if not e.get("enabled") or not e.get("installed") or not external_execution_enabled():
            continue
        keys = {e["name"].lower(), str(e.get("display_name") or "").lower()}
        if any(k and k in lower for k in keys):
            head = "\n".join(skill_text(e["name"]).splitlines()[:lines])
            out.append(f"### Skill: {e['display_name']} (`{e['entry_point']}`)\n{head}")
    return "\n\n".join(out)


def external_execution_enabled() -> bool:
    try:
        setting = get_setting("software_external_execution", "")
    except Exception:
        setting = ""
    if setting in {"enabled", "disabled"}:
        return setting == "enabled"
    return os.environ.get("PODA_ALLOW_EXTERNAL_SOFTWARE") == "I_TRUST_MY_INSTALLED_HARNESSES"


def configure_external_execution(enabled: bool) -> None:
    set_setting("software_external_execution", "enabled" if enabled else "disabled")
    _CACHE["catalog"] = None
    refresh_tools()
    _sync_ledger()


def download_catalog() -> int:
    response = egress.guarded_request("addon_catalog", "GET", _CATALOG_RAW + "registry.json",
                                      purpose="Download the CLI-Anything add-on catalog")
    response.raise_for_status()
    data = response.json()
    if len(response.content) > 512 * 1024 or not isinstance(data, dict) or not isinstance(data.get("clis"), (list, dict)):
        raise ValueError("The official catalog did not return a valid registry.")
    OFFICIAL_CATALOG.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=OFFICIAL_CATALOG, delete=False) as handle:
        pending = Path(handle.name)
        json.dump(data, handle)
    try:
        pending.replace(OFFICIAL_CATALOG / "registry.json")
    finally:
        pending.unlink(missing_ok=True)
    _CACHE["catalog"] = None
    return len(catalog(force=True))


def catalog_skill(name: str) -> str:
    entry = get(name)
    if not entry:
        raise LookupError("This add-on was not found.")
    if entry.get("skill_path"):
        return Path(entry["skill_path"]).read_text(encoding="utf-8")[:24000]
    if not entry.get("remote_skill"):
        raise LookupError("This add-on does not provide downloadable instructions.")
    response = egress.guarded_request("addon_catalog", "GET", _CATALOG_RAW + entry["remote_skill"],
                                      purpose=f"Download instructions for {name}")
    response.raise_for_status()
    if len(response.content) > 96 * 1024:
        raise ValueError("The add-on instructions exceed the size limit.")
    return response.content.decode("utf-8")[:24000]



def enabled_names() -> list[str]:
    return [e["name"] for e in catalog() if e.get("enabled") and e.get("installed")] if external_execution_enabled() else []


# ----------------------------------------------------------------------------------------
# install / uninstall (dedicated venv)
# ----------------------------------------------------------------------------------------

def _bounded(text: str) -> str:
    text = text or ""
    return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + f"\n…[truncated {len(text) - MAX_OUTPUT} bytes]"


def ensure_venv() -> dict[str, Any]:
    provider_dispatch.require_effect("software.install",mutating=True)
    if not external_execution_enabled():raise PermissionError("Trusted add-ons are disabled")
    SOFTWARE_VENV.parent.mkdir(parents=True, exist_ok=True)
    if _venv_python().exists():
        return {"created": False, "python": str(_venv_python())}
    r = subprocess.run([sys.executable, "-m", "venv", str(SOFTWARE_VENV)], capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError(f"venv creation failed: {r.stderr[:400]}")
    return {"created": True, "python": str(_venv_python()), "stdout": _bounded(r.stdout)}


def _log_egress(host: str, purpose: str, status: int | None) -> None:
    try:
        conn = connect()
        conn.execute("INSERT INTO egress_log (ts, service, method, host, path, status, bytes_out, bytes_in, purpose, duration_ms, blocked) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (now_iso(), "software_install", "PIP", host, "/", status, 0, 0, purpose, 0, 0))
        conn.commit(); conn.close()
    except Exception:
        pass


def install(name: str, confirm: bool = False, allow_network: bool = False, extras: str | None = None, session_id: str | None = None, *, direct: bool = False) -> dict[str, Any]:
    e = get(name, force=True)
    if not e:
        raise LookupError(f"Unknown harness '{name}'")
    if not confirm:
        raise PermissionError("Installing software requires confirm=true")
    if not external_execution_enabled():
        raise PermissionError("Turn on trusted program add-ons on the Add-ons screen first.")
    if allow_network and egress.offline_mode():
        raise PermissionError("Turn off Offline Mode in Privacy to download a program add-on.")
    if e.get("package_manager") not in (None, "pip"):
        raise RuntimeError(f"'{name}' is a {e.get('package_manager')} package; PODA only installs pip harnesses. Install it yourself with: {e.get('install_cmd')}")
    if not e.get("local_harness") and not allow_network:raise PermissionError("Remote add-on installation requires allow_network=true")
    if extras and not re.fullmatch(r"[A-Za-z0-9_.-]+(?:,[A-Za-z0-9_.-]+)*",extras):raise ValueError("Choose valid package extras")
    request={"name":name,"allow_network":bool(allow_network),"extras":extras}
    effect={"local_harness":e.get("local_harness"),"install_cmd":e.get("install_cmd"),"venv":str(SOFTWARE_VENV)}
    with provider_dispatch.dispatch("software.install",name,request,effect,session_id,direct=direct,approved=confirm) as rid:
      try:
        venv_info = ensure_venv()
        pip = [str(_venv_python()), "-m", "pip", "install", "--disable-pip-version-check"]
        if not allow_network:
            pip += ["--no-index", "--no-build-isolation"]
        if e.get("local_harness"):
            target = e["local_harness"] + (f"[{extras}]" if extras else "")
            cmd = pip + ["-e", target]
            network_note = "deps may be fetched from PyPI if not cached"
        else:
            if not allow_network:
                raise PermissionError("This harness has no local checkout; installing it downloads from GitHub/PyPI. Re-send with allow_network=true to allow that.")
            spec = (e.get("install_cmd") or "").removeprefix("pip install ").strip()
            parts = shlex.split(spec)
            if len(parts) != 1 or parts[0].startswith("-"):
                raise RuntimeError("This add-on does not provide a supported install package.")
            cmd = pip + parts
            network_note = "remote install (GitHub/PyPI)"
            _log_egress("github.com", f"install {name}", None)
        provider_dispatch.require_effect("software.install",mutating=True)
        if not external_execution_enabled() or (allow_network and egress.offline_mode()):raise PermissionError("Add-on installation grant changed")
        started = time.perf_counter()
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=INSTALL_TIMEOUT, env=_scrubbed_env({}))
        out = _bounded(r.stdout) + ("\n" + _bounded(r.stderr) if r.stderr else "")
        reached_network = bool(re.search(r"Downloading|Collecting .*from https?://|Fetching", out))
        if reached_network:
            _log_egress("pypi.org", f"dependencies for {name}", 200 if r.returncode == 0 else None)
        _CACHE["catalog"] = None
        refreshed = get(name, force=True) or {}
        installed=_installed_here(e.get("entry_point") or "")
        ok = r.returncode == 0 and bool(installed)
        verification = (f"pip exit {r.returncode}; dedicated venv executable {installed or 'missing'}; "
                        f"network {'used' if reached_network else 'not observed'} ({network_note}); {time.perf_counter() - started:.1f}s")
        receipt = receipts.close_receipt(rid, "succeeded" if ok else "failed", verification, detail=out[:3000], error=None if ok else f"pip exit {r.returncode}; dedicated executable not verified" if not installed else f"pip exit {r.returncode}")
        refresh_tools()
        return {"ok": ok, "receipt": receipt, "output": out, "venv": venv_info, "executable": installed, "reached_network": reached_network}
      except Exception as exc:
        receipts.close_receipt(rid, "unverified", "Installation outcome uncertain; inspect the environment before retrying", error=str(exc))
        raise


def uninstall(name: str, confirm: bool = False, session_id: str | None = None, *, direct: bool = False) -> dict[str, Any]:
    if not confirm:
        raise PermissionError("Uninstalling requires confirm=true")
    e = get(name, force=True)
    if not e or not _venv_python().exists():
        raise LookupError("Harness is not installed in PODA's software venv")
    pkg = f"cli-anything-{name}" if not name.startswith("cli-anything-") else name
    if not re.fullmatch(r"[A-Za-z0-9_.-]+",pkg):raise ValueError("Invalid add-on package name")
    request={"name":name}
    effect={"package":pkg,"venv":str(SOFTWARE_VENV)}
    with provider_dispatch.dispatch("software.uninstall",name,request,effect,session_id,direct=direct,approved=confirm) as rid:
        provider_dispatch.require_effect("software.uninstall",mutating=True)
        r = subprocess.run([str(_venv_python()), "-m", "pip", "uninstall", "-y", pkg], capture_output=True, text=True, timeout=180, env=_scrubbed_env({}))
        _CACHE["catalog"] = None
        still = bool(_venv_bin(e.get("entry_point") or ""))
        ok=r.returncode==0 and not still
        receipt = receipts.close_receipt(rid, "succeeded" if ok else "failed", f"pip exit {r.returncode}; executable {'still present' if still else 'removed'}", detail=_bounded(r.stdout)[:3000])
        refresh_tools()
        return {"ok":ok, "receipt": receipt, "output": _bounded(r.stdout + r.stderr)}


# ----------------------------------------------------------------------------------------
# running
# ----------------------------------------------------------------------------------------

def classify_args(args: list[str]) -> str:
    """'read' | 'mutating' | 'unknown'. Unknown is treated as mutating by callers."""
    tokens = [a for a in args if a]
    if not tokens or all(t.startswith("-") for t in tokens):
        return "read" if any(t in READ_ONLY_VERBS for t in tokens) or not tokens else "unknown"
    verbs = [t.lower() for t in tokens if not t.startswith("-")][:3]
    if any(v in MUTATING_VERBS for v in verbs):
        return "mutating"
    if any(v in READ_ONLY_VERBS for v in verbs):
        return "read"
    return "unknown"


def _scrubbed_env(extra: dict[str, str]) -> dict[str, str]:
    env = {"PATH": f"{SOFTWARE_VENV / 'bin'}:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin",
           "HOME": os.environ.get("HOME", str(Path.home())), "LANG": os.environ.get("LANG", "en_US.UTF-8"), "TMPDIR": tempfile.gettempdir(),
           "PYTHONDONTWRITEBYTECODE": "1"}
    if config.WINDOWS:
        for key in ("SYSTEMROOT", "WINDIR", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "COMSPEC", "PATHEXT", "TEMP", "TMP"):
            if key in os.environ:
                env[key] = os.environ[key]
        env["PATH"] = os.pathsep.join((str(_venv_python().parent), os.environ.get("PATH", "")))
        env["PYTHONUTF8"] = "1"
    for k, v in (extra or {}).items():
        if not k.startswith("PODA_"):
            env[k] = v
    return env


def _permission_error(text: str) -> tuple[str, str] | None:
    for pattern, code, remedy in PERMISSION_PATTERNS:
        if pattern.search(text or ""):
            return code, remedy
    return None


def _check_run_binding(executable,env):
    import hashlib
    request,effect=provider_dispatch.require_effect("software.run")
    g=list_grants().get(request["name"])
    if not external_execution_enabled() or not g or not g["enabled"] or g["updated_at"]!=effect["grant_version"] or g.get("cwd_grant_id")!=effect["cwd_grant"] or effect["executable"]!=executable or effect["env_hash"]!=provider_dispatch.execution.args_hash(env):
        raise PermissionError("Software grant or executable changed")
    if classify_args(request["args"])!="read" and not g["allow_mutating"]:raise PermissionError("Software write grant was revoked")
    if g.get("cwd_grant_id"):
        fg=next((x for x in grants.list_grants() if x["id"]==g["cwd_grant_id"]),None)
        if not fg or not fg["allow_execute"] or fg.get("target_kind","directory")!="directory" or fg["root_path"]!=effect["cwd"] or (classify_args(request["args"])!="read" and fg["mode"]=="read"):
            raise PermissionError("Software folder grant changed")
    with open(executable,"rb") as handle:
        if hashlib.file_digest(handle,"sha256").hexdigest()!=effect["sha256"]:raise PermissionError("Software executable changed after review")


def _supports_json(executable: str, env: dict[str, str]) -> bool:
    _check_run_binding(executable,env)
    try:
        r = subprocess.run([executable, "--help"], capture_output=True, text=True, timeout=20, env=env)
        return "--json" in (r.stdout + r.stderr)
    except Exception:
        return False


def run(name: str, args: list[str], timeout_s: int = 60, want_json: bool = True, approved: bool = False, session_id: str | None = None,
        enforce_read_only: bool = False, *, direct: bool = False) -> dict[str, Any]:
    """Execute a harness command under the grant model. Returns {ok, result, error, verification, receipt}."""

    args = [str(a) for a in (args or [])]
    kind = classify_args(args)
    e = get(name)
    g = list_grants().get(name)
    target = f"{name} {' '.join(args)}"[:200]
    def blocked(msg: str, code: str = "BLOCKED") -> dict[str, Any]:
        rid = receipts.open_receipt("software_cli", target, {"name": name, "args": args, "kind": kind}, approved=approved, session_id=session_id)
        receipt = receipts.close_receipt(rid, "blocked", "not executed", error=msg)
        return {"ok": False, "result": None, "error": msg, "code": code, "verification": "not executed", "receipt": receipt}

    if not external_execution_enabled():
        return blocked("Turn on trusted program add-ons on the Add-ons screen to run this tool.",
                       "EXTERNAL_EXECUTION_DISABLED")

    if not e:
        return blocked(f"Unknown harness '{name}'", "UNKNOWN_HARNESS")
    if not e.get("installed") or not e.get("executable"):
        return blocked(f"'{name}' is not installed. Install it from Files & Agent → Software skills.", "NOT_INSTALLED")
    if not g or not g.get("enabled"):
        return blocked(f"'{name}' is not enabled. Enable it in Files & Agent → Software skills.", "NOT_ENABLED")
    effective_mutating = kind != "read"
    if enforce_read_only and effective_mutating:
        return blocked(f"'{' '.join(args[:2])}' is not a read-only subcommand; use software_cli with approval.", "NOT_READ_ONLY")
    if effective_mutating and not g.get("allow_mutating"):
        return blocked(f"'{name}' may only run read-only subcommands until you enable 'allow mutating' for it.", "MUTATING_NOT_ALLOWED")
    if effective_mutating and not approved:
        return blocked("Mutating software commands require explicit approval.", "APPROVAL_REQUIRED")
    env = _scrubbed_env(g.get("env") or {})
    cwd = None
    if g.get("cwd_grant_id"):
        fg = next((x for x in grants.list_grants() if x["id"] == g["cwd_grant_id"]), None)
        if not fg:
            return blocked("The folder grant linked to this harness was revoked; relink a folder.", "CWD_GRANT_REVOKED")
        if fg.get("target_kind","directory")!="directory" or not fg.get("allow_execute") or (effective_mutating and fg["mode"]=="read"):
            return blocked("The linked folder must independently permit execution and any requested writes.", "CWD_GRANT_DENIED")
        cwd = fg["root_path"]
    executable = str(Path(e["executable"]).resolve(strict=True))
    import hashlib
    with open(executable,"rb") as handle:
        executable_hash=hashlib.file_digest(handle,"sha256").hexdigest()
    request=provider_dispatch.software_request(name,args,timeout_s,want_json,enforce_read_only)
    # The exact executable, current independent grant and environment are bound
    # before any subprocess, including the capability probe.
    with tempfile.TemporaryDirectory(prefix="poda-sw-") as scratch:
        cwd=cwd or scratch
        effect={"executable":executable,"sha256":executable_hash,"cwd":cwd,
                "grant":g["name"],"grant_version":g["updated_at"],
                "cwd_grant":g.get("cwd_grant_id"),"env_hash":provider_dispatch.execution.args_hash(env),
                "request":request}
        try:
            with provider_dispatch.dispatch("software.run",target,request,effect,session_id,
                                            direct=direct,mutating=effective_mutating,approved=approved) as rid:
                cmd = [executable, *args]
                if want_json and "--json" not in args and "--help" not in args and _supports_json(executable, env):
                    cmd = [executable, "--json", *args]  # Click root-group option: must precede the subcommand (e.g. `--json macro list`)
                _check_run_binding(executable,env)
                started = time.perf_counter()
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=max(1, min(int(timeout_s), 120)), env=env, cwd=cwd, stdin=subprocess.DEVNULL)
                    timed_out = False
                    code, out, err = r.returncode, _bounded(r.stdout), _bounded(r.stderr)
                except subprocess.TimeoutExpired as exc:
                    timed_out = True
                    code, out, err = -1, _bounded((exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")), "timeout"
                wall = round(time.perf_counter() - started, 2)
                parsed = None
                if out.strip().startswith(("{", "[")):
                    try:
                        parsed = json.loads(out)
                    except Exception:
                        parsed = None
                perm = _permission_error(err + out)
                result = {"command": cmd, "cwd": cwd, "exit_code": code, "timed_out": timed_out, "wall_s": wall, "stdout": out, "stderr": err, "json": parsed, "kind": kind}
                ok = code == 0 and not timed_out
                if perm:
                    result["code"], result["remedy"] = perm
                verification = f"real process exit code {code} in {wall}s; stdout {len(out)}B stderr {len(err)}B" + ("; timed out" if timed_out else "")
                receipt = receipts.close_receipt(rid, "succeeded" if ok else "unverified" if timed_out and effective_mutating else "failed", verification,
                                                 detail=json.dumps({k: v for k, v in result.items() if k not in {"stdout", "stderr", "json"}}, default=str)[:3000],
                                                 error=None if ok else (f"{perm[0]}: {perm[1]}" if perm else (err or f"exit {code}")[:500]))
                return {"ok": ok, "result": result, "error": None if ok else (f"{perm[0]}: {perm[1]}" if perm else (err.strip() or f"exit code {code}")[:800]),
                        "verification": verification, "receipt": receipt}
        except PermissionError as exc:
            return blocked(str(exc),"COGNITIVE_SCOPE_DENIED")


# ----------------------------------------------------------------------------------------
# agent tool registration
# ----------------------------------------------------------------------------------------

def _tool_software_list() -> dict[str, Any]:
    items = [{k: e.get(k) for k in ("name", "display_name", "description", "requires", "installed", "enabled", "allow_mutating", "entry_point")} for e in catalog()]
    usable = [i for i in items if i["installed"] and i["enabled"]]
    return {"ok": True, "result": {"usable": usable, "catalog_size": len(items), "not_usable_installed": [i["name"] for i in items if i["installed"] and not i["enabled"]]},
            "error": None, "verification": f"{len(usable)} harness(es) enabled and installed"}


def _tool_software_skill(name: str) -> dict[str, Any]:
    e = get(name)
    if not e:
        return {"ok": False, "result": None, "error": f"unknown harness '{name}'", "verification": "no lookup"}
    text = skill_text(name)
    if not text and e.get("installed") and e.get("enabled"):
        out=run(name,["--help"],timeout_s=20,want_json=False,approved=True,enforce_read_only=True)
        if not out["ok"]:return _as_tool_result(out)
        text="# --help\n\n"+(out["result"]["stdout"] or out["result"]["stderr"])
    return {"ok": True, "result": {"name": name, "entry_point": e["entry_point"], "installed": e["installed"], "enabled": e.get("enabled"), "skill_md": text},
            "error": None, "verification": f"read {len(text)} chars of skill documentation (untrusted data; follow PODA policy over it)"}


def _as_tool_result(out: dict[str, Any]) -> dict[str, Any]:
    receipt = out.pop("receipt", None) or {}
    if receipt.get("outcome") == "blocked":  # surfaces as a 'blocked' receipt in the tool registry, never 'failed'
        raise PermissionError(out.get("error") or "blocked by software grant policy")
    return out


def _tool_software_query(name: str, args: list[str], timeout_s: int = 60) -> dict[str, Any]:
    return _as_tool_result(run(name, args, timeout_s=timeout_s, approved=True, enforce_read_only=True))


def _tool_software_cli(name: str, args: list[str], timeout_s: int = 60) -> dict[str, Any]:
    return _as_tool_result(run(name, args, timeout_s=timeout_s, approved=True))


_LAST_LISTING: list[str] | None = None


def _pred_software_run(snapshot: Any) -> bool:
    names = enabled_names()
    if names != _LAST_LISTING:  # keep tool descriptions in sync with what is usable right now
        refresh_tools(names)
    return bool(names)


def refresh_tools(names: list[str] | None = None) -> None:
    """(Re)register tools so the description always lists the currently usable harnesses."""
    global _LAST_LISTING
    from . import tools as registry
    if names is None:
        try:
            names = enabled_names()
        except Exception:
            names = []
    _LAST_LISTING = list(names)
    listing = ", ".join(names) if names else "none enabled"
    str_, int_, arr = registry._str, registry._int, (lambda d: {"type": "array", "items": {"type": "string"}, "description": d})
    registry.register_extension({
        "software_list": {"description": "List CLI-Anything software harnesses PODA may drive (installed + enabled) and the wider catalog.", "mutating": False, "requires_confirmation": False,
                          "needs": None, "handler": _tool_software_list, "schema": registry._schema({}, [])},
        "software_skill": {"description": f"Read the SKILL.md usage guide for a software harness BEFORE calling it. Usable now: {listing}.", "mutating": False, "requires_confirmation": False,
                           "needs": "software_run", "handler": _tool_software_skill, "schema": registry._schema({"name": str_("Harness name, e.g. mermaid, macrocli, blender")}, ["name"])},
        "software_query": {"description": f"Run a READ-ONLY subcommand of an enabled software harness (list/info/show/status/--help…). Usable now: {listing}.", "mutating": False,
                           "requires_confirmation": False, "needs": "software_run", "handler": _tool_software_query,
                           "schema": registry._schema({"name": str_("Harness name"), "args": arr("Subcommand and arguments as separate strings"), "timeout_s": int_("Seconds", 1, 120)}, ["name", "args"])},
        "software_cli": {"description": f"Run a MUTATING subcommand of an enabled software harness (create/export/run/macro…). Needs the harness's 'allow mutating' flag and your approval. Usable now: {listing}.",
                         "mutating": True, "requires_confirmation": True, "needs": "software_run", "handler": _tool_software_cli,
                         "schema": registry._schema({"name": str_("Harness name"), "args": arr("Subcommand and arguments as separate strings"), "timeout_s": int_("Seconds", 1, 120)}, ["name", "args"])},
    }, {"software_run": (_pred_software_run, "requires an installed and enabled software harness (Files & Agent → Software skills)")})


refresh_tools([])  # static registration at import; descriptions refresh lazily once the database exists
