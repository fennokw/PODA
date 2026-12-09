"""Explicit conversation-scoped messaging access, kept local except for provider APIs."""
from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from contextlib import contextmanager
from contextvars import ContextVar
from ...brain import provider_dispatch,execution
from dataclasses import dataclass
from typing import Any

from ...runtime.db import get_setting, set_setting
from ...security import egress, keychain
from . import apple

_KEY = 'messaging_access_v1'
_GROUPME_SERVICE = 'messaging-groupme'
_DELIVERY=ContextVar("messaging_delivery_grant",default=None)


def config() -> dict:
    try:
        value = json.loads(get_setting(_KEY, '') or '{}')
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def set_access(provider: str, chats: list[str], *, read: bool, write: bool, all_chats: bool = False) -> dict:
    if provider not in CHANNELS or len(chats) > 500 or any(not isinstance(x, str) or not x or len(x) > 300 for x in chats):
        raise ValueError('Choose up to 500 valid conversations.')
    available_rows = list_chats(provider) if (read or write) and not all_chats else []
    available = {row['id'] for row in available_rows} if (read or write) and not all_chats else set(chats)
    if not set(chats).issubset(available):
        raise ValueError('Choose conversations from the current provider list.')
    data = config()
    # Cache display labels at the time of an explicit grant. Daily Automation
    # can show these selected conversations without an expensive full inbox scan.
    labels = {row['id']: row.get('name') or row['id'] for row in available_rows if row['id'] in chats}
    data[provider] = {'chats': sorted(set(chats)), 'read': bool(read), 'write': bool(write),
                      'all_chats': bool(all_chats), 'labels': labels}
    set_setting(_KEY, json.dumps(data))
    return data[provider]


def _groupme_request(method: str, path: str, payload: dict | None = None) -> Any:
    if method.upper()!="GET":provider_dispatch.consume_wire("groupme",method,path,payload)
    token = keychain.keychain_get(_GROUPME_SERVICE, 'token')
    if not token:
        raise RuntimeError('Connect GroupMe first.')
    response = egress.guarded_request('groupme', method, 'https://api.groupme.com/v3/' + path,
                                      headers={'X-Access-Token': token}, json_body=payload,
                                      purpose='GroupMe messaging')
    if response.status_code == 304:
        return {}
    if response.status_code >= 400:
        raise RuntimeError(f'GroupMe rejected the request (HTTP {response.status_code}).')
    return response.json().get('response') or {}


def normalize_identity(value: str) -> str:
    value = str(value or '').strip().casefold()
    if '@' in value:
        return value
    digits = re.sub(r'\D', '', value)
    if len(digits) == 10:
        digits = '1' + digits
    return '+' + digits if 7 <= len(digits) <= 15 else value


@dataclass(frozen=True)
class Delivery:
    submitted: bool
    verified: bool
    message_id: str = ""
    note: str = ""

    def as_dict(self):
        return {"submitted": self.submitted, "verified": self.verified,
                "message_id": self.message_id, "note": self.note}


class Channel(ABC):
    """Transport-independent adapter. Only the service below grants access."""
    id: str
    label: str
    max_message: int

    @abstractmethod
    def status(self) -> str: ...

    @abstractmethod
    def conversations(self, query: str, limit: int) -> list[dict]: ...

    @abstractmethod
    def read(self, chat_id: str, limit: int) -> list[dict]: ...

    @abstractmethod
    def send(self, chat_id: str, text: str) -> Delivery: ...


class AppleChannel(Channel):
    id, label, max_message = "apple", "Apple Messages", 4000

    def status(self):
        import sys
        return "local_permission_required" if sys.platform == "darwin" else "unsupported_platform"

    def conversations(self, query, limit):
        names = {normalize_identity(k): v for k, v in apple.contact_names().items()}
        result = []
        for row in apple.chats(limit=10000):
            participants = row.get("participants") or row.get("chat_identifier") or ""
            resolved = ", ".join(names.get(normalize_identity(p), p) for p in participants.split(", ") if p)
            name = row.get("display_name") or resolved or "Conversation"
            if not query or query.casefold() in (name + " " + participants).casefold():
                result.append({"id": row["guid"], "name": name, "service": row.get("service_name"),
                               "participants": participants, "participant_count": row.get("participant_count", 0)})
        return result[:limit]

    def read(self, chat_id, limit):
        return apple.messages(chat_id, newest=True, limit=limit)

    def send(self, chat_id, text):
        with provider_dispatch.wire_effect("apple_messages","SEND",chat_id,{"text":text}):
            apple.send(chat_id, text)
        return Delivery(True, False, note="Messages.app accepted the send; delivery was not independently verified.")


class GroupMeChannel(Channel):
    id, label, max_message = "groupme", "GroupMe", 1000

    def status(self):
        return "configured" if keychain.keychain_exists(_GROUPME_SERVICE, "token") else "disconnected"

    def conversations(self, query, limit):
        groups = _groupme_request("GET", "groups?per_page=100&omit=memberships")
        return [{"id": str(row["id"]), "name": str(row.get("name") or "Group")[:120], "service": self.label}
                for row in groups if re.fullmatch(r"[0-9]+", str(row.get("id") or ""))
                and (not query or query.casefold() in str(row.get("name") or "").casefold())][:limit]

    def read(self, chat_id, limit):
        if not re.fullmatch(r"[0-9]+", chat_id):
            raise ValueError("Invalid conversation.")
        data = _groupme_request("GET", f"groups/{chat_id}/messages?limit={max(1,min(limit,100))}")
        return [{"id": str(m.get("id") or ""), "sender": str(m.get("name") or ""),
                 "text": str(m.get("text") or "")[:10000], "date": m.get("created_at"),
                 "sender_id": str(m.get("user_id") or ""), "sender_type": str(m.get("sender_type") or "")}
                for m in data.get("messages", [])]

    def send(self, chat_id, text):
        import uuid
        if not re.fullmatch(r"[0-9]+", chat_id):
            raise ValueError("Invalid conversation.")
        path=f"groups/{chat_id}/messages"
        payload={"message":{"source_guid":str(uuid.uuid4()),"text":text}}
        with provider_dispatch.wire_effect("groupme","POST",path,payload):
            response=_groupme_request("POST",path,payload)
        message = response.get("message") or {}
        if not message.get("id"):
            raise RuntimeError("GroupMe accepted the request but did not return a message ID; check the conversation before retrying.")
        return Delivery(True, True, str(message["id"]))


CHANNELS = {channel.id: channel for channel in (AppleChannel(), GroupMeChannel())}


def channel_for(provider):
    if provider not in CHANNELS:
        raise ValueError("Unsupported messaging provider.")
    return CHANNELS[provider]


def channel_catalog():
    access = config()
    result = []
    for channel in CHANNELS.values():
        grant = access.get(channel.id) or {}
        try:
            status = channel.status()
        except Exception:
            status = "error"
        result.append({"id": channel.id, "label": channel.label, "status": status,
                       "max_message": channel.max_message, "read": bool(grant.get("read")),
                       "write": bool(grant.get("write")), "all_chats": bool(grant.get("all_chats")),
                       "selected_count": len(grant.get("chats") or [])})
    return result


def list_chats(provider: str, query: str = "", limit: int = 10000) -> list[dict]:
    return channel_for(provider).conversations(query, max(1,min(limit,10000)))


def allowed(provider: str, chat_id: str, action: str) -> bool:
    grant = config().get(provider) or {}
    return bool(grant.get(action) and (grant.get('all_chats') or chat_id in (grant.get('chats') or [])))


def _redact_key(items: list[dict]) -> list[dict]:
    # Only the legacy remote mode embeds a secret after /poda. Natural prefix
    # commands have no secret and must remain readable to the local assistant.
    try:
        from . import remote
        secret = keychain.keychain_get(remote._SECRET_SERVICE, 'secret') if remote.config().get('enabled') else None
    except Exception:
        secret = None
    for item in items:
        text = item.get('text') or ''
        parts = text.split(None, 2)
        if secret and len(parts) >= 2 and parts[0].lower() == '/poda' and parts[1] == secret:
            item['text'] = '/poda [private key]' + (' ' + parts[2] if len(parts) == 3 else '')
    return items


def read(provider: str, chat_id: str, limit: int = 30) -> list[dict]:
    if not allowed(provider, chat_id, "read"):
        raise PermissionError("Reading this conversation is not enabled in Messages settings.")
    return _redact_key(channel_for(provider).read(chat_id, limit))


@contextmanager
def delivery_scope(source,occurrence,provider,chat_id,text,authorize):
    """Bind one trusted, already-authorized non-chat delivery occurrence.

    The caller retains its independent schedule/monitor/notification grant;
    the authorization callback is checked again immediately before sending.
    The scope cannot replace a live chat handler or be reused.
    """
    if source not in {"daily","remote","monitor","notification"} or not occurrence or not callable(authorize):
        raise PermissionError("Invalid delivery grant")
    if _DELIVERY.get() is not None or execution.ACTIVE.get() is not None:
        raise PermissionError("Delegated delivery cannot replace a cognitive scope")
    value={"source":source,"occurrence":str(occurrence),"provider":provider,"conversation_id":chat_id,
           "text":text,"authorize":authorize,"used":False}
    token=_DELIVERY.set(value)
    try:yield
    finally:_DELIVERY.reset(token)

def send(provider: str, chat_id: str, text: str, *, original_text=None) -> dict:
    if egress.offline_mode():
        raise PermissionError("PODA is in Offline Mode; message sending is disabled.")
    if not allowed(provider, chat_id, "write"):
        raise PermissionError("Sending to this conversation is not enabled in Messages settings.")
    channel = channel_for(provider)
    if not text or len(text) > channel.max_message:
        raise ValueError(f"Message must contain 1 to {channel.max_message} characters.")
    delegated=_DELIVERY.get()
    if delegated:
        if delegated["used"] or (provider,chat_id,text)!=(delegated["provider"],delegated["conversation_id"],delegated["text"]) or original_text is not None:
            raise PermissionError("Delivery differs from its exact authorized occurrence")
        if not delegated["authorize"]():raise PermissionError("Delivery authorization expired")
        delegated["used"]=True
        operation="messages.delivery"
        request={k:delegated[k] for k in ("source","occurrence","provider","conversation_id","text")}
    else:
        operation="messages.send"
        request={"provider":provider,"conversation_id":chat_id,"text":text if original_text is None else original_text}
        expected=request["text"] if request["text"].startswith("[PODA]:") else "[PODA]: "+request["text"]
        if text!=expected:raise PermissionError("Message body differs from reviewed request")
    effect={"provider":provider,"conversation_id":chat_id,"text":text}
    from ...agent import receipts
    with provider_dispatch.dispatch(operation,chat_id,request,effect,direct=bool(delegated)) as rid:
        # Recheck mutable grants after claiming, not only while planning.
        if egress.offline_mode() or not allowed(provider,chat_id,"write") or (delegated and not delegated["authorize"]()):
            receipts.close_receipt(rid,"blocked","No message dispatched; authorization changed")
            raise PermissionError("Message sending authorization changed")
        result=channel.send(chat_id,text).as_dict()
        verified=bool(result.get("submitted") and result.get("verified") and result.get("message_id"))
        result["verified"]=verified
        receipt=receipts.close_receipt(rid,"succeeded" if verified else "unverified",
            "Provider accepted message with exact message ID" if verified else None,
            detail=result.get("note") or "Delivery acceptance not independently verified")
        return {**result,"receipt_id":receipt["id"]}
