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

# Trusted optional connector descriptors. Never populated by a model or a plan.
from .virtualdj_local import MASTER_APPROVAL_CAPABILITIES as _OPTIONAL_MASTER
_MASTER_APPROVAL=MappingProxyType(dict(_OPTIONAL_MASTER))

def master_approval(tool,scope,args):
    check=_MASTER_APPROVAL.get(tool)
    return bool(check and check(scope,args))
