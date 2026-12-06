#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$(dirname "$0")"
ROOT="$(pwd -P)"
NO_LAUNCH=0
RESET_NATIVE=0
for arg in "$@"; do
  case "$arg" in
    --no-launch) NO_LAUNCH=1 ;;
    --reset-computer-use) RESET_NATIVE=1 ;;
    *) echo "Unknown option: $arg"; exit 2 ;;
  esac
done
export PODA_INSTALL_TARGET="$HOME/Applications/PODA.app"

if [ "$(uname -m)" != arm64 ]; then
  echo "This build requires an Apple Silicon Mac and a native Terminal session."
  exit 1
fi
if ! command -v npm >/dev/null || ! command -v python3 >/dev/null; then
  echo "Install Node.js 24 and Python 3.11 or newer, then run Install-PODA.command again."
  exit 1
fi

# Keep the running app bundle intact while another backend owns this profile.
python3 - <<'PYTHON'
from pathlib import Path
from poda_app.runtime.instance import DataDirectoryInUse, claim_data_directory
try:
    import os
    candidates = [Path(os.environ["PODA_INSTALL_TARGET"]), Path.home() / "Desktop/PODA.app",
                  Path.home() / "Desktop/PODA Desktop.app", Path("dist/desktop/PODA-darwin-arm64/PODA.app")]
    installed = next((p.resolve() for p in candidates if (p / "Contents/Resources/backend/desktop_backend.py").is_file()), candidates[-1].resolve())
    installed_backend = installed / "Contents/Resources/backend/desktop_backend.py"
    with claim_data_directory(wait_seconds=18, desktop_entrypoint=installed_backend):
        pass
except DataDirectoryInUse as exc:
    raise SystemExit(f"{exc}\nIf the other server is running in Terminal, stop it there before reinstalling.") from None
PYTHON

(
  cd desktop
  npm ci --ignore-scripts
  npm run package:mac
)
APP="$ROOT/dist/desktop/PODA-darwin-arm64/PODA.app"
"$APP/Contents/Resources/backend/SETUP_DESKTOP.command"

# CI retains the build output; interactive installs use one stable app location.
if [ "$NO_LAUNCH" -eq 0 ]; then
  mkdir -p "$HOME/Applications"
  DEST="$PODA_INSTALL_TARGET"
  if [ -L "$DEST" ]; then
    echo "Refusing to overwrite a symlink at $DEST"; exit 1
  fi
  if [ -e "$DEST" ]; then
    ID="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$DEST/Contents/Info.plist" 2>/dev/null || true)"
    [ "$ID" = com.fennokw.poda ] || { echo "Refusing to replace unrelated application at $DEST"; exit 1; }
  fi
  STAGING="$(mktemp -d "$HOME/Applications/.poda-install.XXXXXX")"
  /usr/bin/ditto "$APP" "$STAGING/PODA.app"
  /usr/bin/codesign --verify --deep --strict "$STAGING/PODA.app"
  if [ -e "$DEST" ]; then mv "$DEST" "$STAGING/previous.app"; fi
  if ! mv "$STAGING/PODA.app" "$DEST"; then
    if [ -e "$STAGING/previous.app" ]; then mv "$STAGING/previous.app" "$DEST"; fi
    exit 1
  fi
  rm -rf "$STAGING"
  # Avoid registering an extra new build with the same bundle ID.
  rm -rf "$APP"
  APP="$DEST"
fi

if [ "$RESET_NATIVE" -eq 1 ]; then
  echo "Resetting only PODA computer-use permissions. Your PODA data is untouched."
  for id in com.fennokw.poda com.fennokw.poda.native; do
    for service in Accessibility PostEvent ScreenCapture; do
      /usr/bin/tccutil reset "$service" "$id" || echo "Could not reset $service for $id; use Computer Use > Repair permissions after launch."
    done
  done
fi

SHORTCUT="$HOME/Desktop/PODA.app"
mkdir -p "$HOME/Desktop"
if [ -e "$SHORTCUT" ] && [ ! -L "$SHORTCUT" ]; then
  SHORTCUT="$HOME/Desktop/PODA Desktop.app"
fi
if [ -e "$SHORTCUT" ] && [ ! -L "$SHORTCUT" ]; then
  echo "A file already exists at $SHORTCUT. Open $APP directly."
else
  ln -sfn "$APP" "$SHORTCUT"
  echo "Shortcut created at $SHORTCUT"
fi
if [ "$NO_LAUNCH" -eq 0 ]; then
  open "$APP"
fi
