"""Exact local application record effects under the shared cognitive boundary.

Typed UI operations have their own direct receipt. Registered model tools use
their live reviewed parent. Neither path grants connector permissions.
"""
from contextlib import contextmanager
from . import provider_dispatch as dispatch
from ..agent import receipts


@contextmanager
def operation(name,request,*,direct=False,validate=None):
    if direct:
        with dispatch.dispatch(name,request.get("id") or request.get("task_id"),request,request,direct=True) as rid:
            bound,effect=dispatch.require_effect(name,mutating=True)
            if bound!=request or effect!=request:raise PermissionError("Local record payload changed")
            yield
            receipts.close_receipt(rid,"succeeded","Local record committed and read back")
    else:
        if validate is None:raise PermissionError("Local record requires a matching cognitive handler")
        dispatch.claim_local_effect(name,request,validate)
        yield
