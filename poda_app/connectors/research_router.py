from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, SecretStr

from ..runtime.db import set_setting
from ..security import keychain
from . import research

router = APIRouter(prefix="/connections/web", tags=["research"])


class WebSettings(BaseModel):
    enabled: bool
    automatic: bool | None = None
    search_key: SecretStr | None = None
    provider: str | None = None
    searxng_port: int | None = None


@router.get("")
def status():
    return research.status()


@router.put("")
def configure(req: WebSettings):
    if req.provider is not None and req.provider not in {"free","searxng","brave"}:
        raise HTTPException(422,"Unsupported public search provider.")
    if req.searxng_port is not None and not 1024<=req.searxng_port<=65535:
        raise HTTPException(422,"Choose a local port between 1024 and 65535.")
    if req.provider is not None:
        set_setting("public_search_provider",req.provider)
    if req.searxng_port is not None:
        set_setting("local_searxng_port",str(req.searxng_port))
    if req.search_key is not None:
        value = req.search_key.get_secret_value().strip()
        try:
            if value:
                if not 8 <= len(value) <= 200 or any(ch.isspace() for ch in value):
                    raise ValueError("Invalid search key.")
                keychain.keychain_set(research.SEARCH_SERVICE, research.SEARCH_ACCOUNT, value)
            else:
                keychain.keychain_delete(research.SEARCH_SERVICE, research.SEARCH_ACCOUNT)
        except Exception as exc:
            raise HTTPException(400, "Check the search key and the operating system credential vault.") from exc
        set_setting("brave_search", "true" if value else "false")
    set_setting("public_web", "true" if req.enabled else "false")
    if req.automatic is not None:
        set_setting("automatic_public_web", "true" if req.automatic else "false")
    return research.status()
