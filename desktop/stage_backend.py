"""Copy this checkout's application source into a desktop runtime."""
from __future__ import annotations

import json
import plistlib
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP_FILES = ("requirements.txt", "PODA_VERSION.txt", "LICENSE")
APP_SUFFIXES = {".py", ".html", ".js", ".css", ".svg"}
APP_RESOURCES = {Path("connectors/notion/bestnds-v1.json")}


def materialize_engine_aliases(runtime: Path) -> None:
    """Keep dylib aliases inside the signed bundle after Electron copies it."""
    for link in runtime.rglob("*"):
        if not link.is_symlink():
            continue
        source = link.resolve(strict=True)
        if not source.is_relative_to(runtime) or not source.is_file():
            raise ValueError(f"Invalid packaged llama.cpp alias: {link.name}")
        link.unlink()
        shutil.copy2(source, link)



def stage(target: Path) -> None:
    if target.exists() and any(target.iterdir()):
        if target != HERE / ".backend" or not (target / "desktop_backend.py").is_file():
            raise ValueError("Use an empty directory to stage the desktop backend.")
        shutil.rmtree(target)

    source = ROOT / "poda_app"
    if not (source / "main.py").is_file():
        raise ValueError("The local PODA application source is missing.")
    for path in source.rglob("*"):
        if "chat-vendor" in path.relative_to(source).parts:
            continue
        if path.is_symlink():
            raise ValueError(f"Refusing a link in the app source: {path.relative_to(ROOT)}")
        relative = path.relative_to(source)
        if not path.is_file() or relative == Path("server.py"):
            continue
        if path.suffix not in APP_SUFFIXES and relative not in APP_RESOURCES:
            continue
        destination = target / path.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    for relative in APP_RESOURCES:
        if not (target / "poda_app" / relative).is_file():
            raise ValueError(f"Missing required desktop resource: {relative}")
    subprocess.run([sys.executable, "-m", "poda_app.runtime.chat_renderers",
                    str(target / "poda_app/static/chat-vendor")], cwd=ROOT, check=True)
    runtime = target / "llama-runtime"
    subprocess.run([sys.executable, "-m", "poda_app.runtime.llama_install", str(runtime)], cwd=ROOT, check=True)
    native_source = target / "desktop/native/PODANative.swift"
    native_source.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HERE / "native/PODANative.swift", native_source)
    if sys.platform == "darwin":
        materialize_engine_aliases(runtime)
        helper = target / "PODA Native.app" / "Contents"
        executable = helper / "MacOS" / "poda-native"
        executable.parent.mkdir(parents=True)
        (helper / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": "com.fennokw.poda.native",
            "CFBundleName": "PODA Native", "CFBundleDisplayName": "PODA Native",
            "CFBundleExecutable": "poda-native", "CFBundlePackageType": "APPL",
            "CFBundleVersion": "1", "CFBundleShortVersionString": "1.0",
            "LSUIElement": True, "NSHighResolutionCapable": True,
        }))
        subprocess.run(["/usr/bin/xcrun", "swiftc", "-O", "-parse-as-library",
                        str(HERE / "native/PODANative.swift"), "-o", str(executable)], check=True)
    for name in APP_FILES:
        shutil.copy2(ROOT / name, target / name)
    if (ROOT / "THIRD_PARTY_NOTICES.md").is_file():
        shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", target / "THIRD_PARTY_NOTICES.md")
    if (ROOT / "LICENSE-PODA").is_file():
        shutil.copy2(ROOT / "LICENSE-PODA", target / "LICENSE-PODA")
    for name in ("desktop_backend.py", *json.loads((HERE / "package.json").read_text(encoding="utf-8"))["podaSetupFiles"]):
        shutil.copy2(HERE / name, target / name)


if __name__ == "__main__":
    stage(Path(sys.argv[1]).resolve())
