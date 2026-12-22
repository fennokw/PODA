"""Conservative two-worker policy. Unknown memory/backend means single worker."""
from __future__ import annotations
import os
import sys
from pathlib import Path

GIB=1024**3

def available_bytes():
    try:
        if sys.platform.startswith("linux"):
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1])*1024
        if sys.platform=="darwin":
            from .hardware import _sysctl
            return int(_sysctl("vm.page_free_count")) * os.sysconf("SC_PAGE_SIZE")
    except (OSError,ValueError,TypeError):
        pass
    return 0

def can_park(item, context, preferences, free=None):
    # Avoid assuming dedicated VRAM headroom; unknown backends fail closed.
    backend=preferences["backend"]
    if backend!="cpu" and not (backend=="auto" and sys.platform=="darwin"):
        return False
    if item.get("vision") or item.get("_brain_adapter"):
        return False
    try:
        weights=Path(item["path"]).stat().st_size
    except (OSError,TypeError,KeyError):
        return False
    required=weights*2 + int(context)*256*1024 + 4*GIB
    return (available_bytes() if free is None else free)>=required
