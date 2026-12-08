"""Trusted built-in observation descriptors; never accepts model-provided registrations.

Optional adapters supply descriptors only, not planning or completion authority.
"""
from types import MappingProxyType
from .virtualdj_verification import TERMINAL_OBSERVATIONS as OPTIONAL_LOCAL_OBSERVATIONS

_TERMINAL_OBSERVATIONS = MappingProxyType({
    "app_window_detected": "desktop_native_windows",
    **OPTIONAL_LOCAL_OBSERVATIONS,
})

def terminal_tool(criterion):
    return _TERMINAL_OBSERVATIONS.get(criterion) if isinstance(criterion, str) else None
