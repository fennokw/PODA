"""Exact local application record effects under the shared cognitive boundary."""
from contextlib import contextmanager,closing
from contextvars import ContextVar
from . import provider_dispatch as dispatch
from ..agent import receipts

ACTIVE=ContextVar("brain_record_effect",default=None)


@contextmanager
def operation(name,request,*,direct=False,validate=None,materialized=None):
    if ACTIVE.get():raise PermissionError("Nested local record operations are not allowed")
    effect=request if materialized is None else materialized
    claim={"name":name,"hash":dispatch.execution.args_hash(effect),"used":False,"direct":direct}
    if direct:
        with dispatch.dispatch(name,request.get("id") or request.get("task_id"),request,effect,direct=True) as rid:
            bound,actual=dispatch.require_effect(name,mutating=True)
            if bound!=request or actual!=effect:raise PermissionError("Local record payload changed")
            token=ACTIVE.set(claim)
            try:
                yield
                receipts.close_receipt(rid,"succeeded","Local record committed and read back")
            finally:ACTIVE.reset(token)
    else:
        if validate is None:raise PermissionError("Local record requires a matching cognitive handler")
        dispatch.claim_local_effect(name,{"request":request,"effect":effect},validate)
        token=ACTIVE.set(claim)
        try:yield
        finally:ACTIVE.reset(token)


def consume(names,effect):
    """The actual record writer consumes the exact materialized effect once."""
    claim=ACTIVE.get()
    if not claim or claim["used"] or claim["name"] not in names or claim["hash"]!=dispatch.execution.args_hash(effect):
        raise PermissionError("Raw local record mutation has no matching cognitive claim")
    if claim["direct"]:
        _,expected=dispatch.require_effect(claim["name"],mutating=True)
        if expected!=effect:raise PermissionError("Record effect changed")
    else:
        from .unattended import recheck_handler
        from ..runtime.db import connect
        recheck_handler(dispatch.HANDLER.get())
        with closing(connect()) as db:dispatch.require_live_handler(db,True)
    claim["used"]=True
