"""Stream provider export records. A conversation or archive never has to fit in RAM."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from pathlib import PurePosixPath
import zipfile

MAX_ARCHIVE_BYTES = 10_000_000_000
MAX_EXPANDED_BYTES = 10_000_000_000
MAX_FILES = 100_000


class ImportArchiveError(ValueError):
    pass


@dataclass
class Turn:
    provider: str
    key: str
    source_id: str
    parent: str
    role: str
    text: str
    at: str | None
    updated: str | None = None


@dataclass
class Conversation:
    provider: str
    source_id: str
    title: str
    at: str | None


def timestamp(value):
    if value is None or value == "":
        return None
    try:
        date = datetime.fromtimestamp(float(value), timezone.utc)
    except (ValueError, TypeError, OverflowError, OSError):
        try:
            date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return date.replace(tzinfo=date.tzinfo or timezone.utc).astimezone(timezone.utc).isoformat()


def body(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(filter(None, (body(part) for part in value)))
    if isinstance(value, dict):
        if value.get("type") in ("thinking", "tool_use", "tool_result", "redacted_thinking"):
            return ""
        for k in ("parts", "text", "content", "value"):
            if k in value:
                return body(value[k])
    return ""


def _value(events, first, keep=True):
    """Consume exactly one value. Skipped metadata/attachments are never assembled."""
    from ijson.common import ObjectBuilder
    builder = ObjectBuilder() if keep else None
    event, value = first
    depth = 0
    while True:
        if builder:
            builder.event(event, value)
        depth += (event in ("start_map", "start_array")) - (event in ("end_map", "end_array"))
        if not depth:
            return builder.value if builder else None
        event, value = next(events)


def _turn(provider, key, node):
    if not isinstance(node, dict):
        return None
    m = node.get("message") if provider == "chatgpt" else node
    if not isinstance(m, dict):
        return None
    author = m.get("author")
    role = (author.get("role") if isinstance(author, dict) else m.get("sender") or m.get("role") or author)
    role = {"human": "user", "claude": "assistant", "bot": "assistant", "ai": "assistant",
            "customer": "user", "chatgpt": "assistant"}.get(role, role) if isinstance(role, str) else None
    if role not in ("assistant", "user"):
        return None
    text = body(m.get("text") or m.get("content"))
    if not text.strip():
        return None
    identifier = str(m.get("uuid") or m.get("id") or key)
    return Turn(provider, key or identifier, identifier, str(node.get("parent") or m.get("parent_message_uuid") or ""),
                role, text, timestamp(m.get("create_time", m.get("created_at", m.get("createdAt")))),
                timestamp(m.get("update_time", m.get("updated_at"))))


def _objects(events, first, member, index, memories=False):
    event, value = first
    if event == "start_array":
        ordinal = 0
        for item in events:
            if item[0] == "end_array":
                break
            yield from _objects(events, item, member, ordinal, memories)
            ordinal += 1
        return
    if event == "string" and memories and value.strip():
        key = hashlib.sha256(value.encode()).hexdigest()
        yield Turn("saved-memory", key, key, "", "user", value, None)
        yield Conversation("saved-memory", "saved-memories", "Imported saved memories", None)
        return
    if event != "start_map":
        _value(events, first, False)
        return
    meta = {}
    provider = None
    for token, name in events:
        if token == "end_map":
            break
        if token != "map_key":
            raise ImportArchiveError("Invalid export object.")
        item = next(events)
        if name in ("conversations", "chats", "data", "memories") and item[0] == "start_array":
            yield from _objects(events, item, member, index, memories or name == "memories")
        elif name == "mapping" and item[0] == "start_map":
            provider = "chatgpt"
            for token, node_id in events:
                if token == "end_map":
                    break
                turn = _turn(provider, str(node_id), _value(events, next(events)))
                if turn:
                    yield turn
        elif name in ("chat_messages", "messages") and item[0] == "start_array":
            provider = "claude"
            for ordinal, element in enumerate(events):
                if element[0] == "end_array":
                    break
                turn = _turn(provider, "", _value(events, element))
                if turn:
                    if not turn.source_id:
                        turn.key = turn.source_id = "ordinal-" + str(ordinal)
                    yield turn
        elif name in ("id", "uuid", "conversation_id", "title", "name", "created_at", "createdAt", "create_time") or (
                memories and name in ("text", "memory", "content", "value")):
            meta[name] = _value(events, item)
        else:
            _value(events, item, False)
    at = timestamp(meta.get("created_at", meta.get("createdAt", meta.get("create_time"))))
    if provider:
        identifier = meta.get("conversation_id") or meta.get("uuid") or meta.get("id") or f"{member}:{index}"
        yield Conversation(provider, str(identifier), str(meta.get("title") or meta.get("name") or "Untitled conversation")[:240], at)
    elif memories:
        text = body(meta.get("memory") or meta.get("text") or meta.get("content") or meta.get("value"))
        if text.strip():
            key = str(meta.get("id") or meta.get("uuid") or hashlib.sha256(text.encode()).hexdigest())
            yield Turn("saved-memory", key, key, "", "user", text, at)
            yield Conversation("saved-memory", "saved-memories", "Imported saved memories", at)


def records(source, filename, stats):
    import ijson
    def parse(handle, name):
        events = iter(ijson.basic_parse(handle))
        try:
            first = next(events)
            memories = "memor" in PurePosixPath(name.lower()).stem
            yield from _objects(events, first, name, 0, memories)
            if next(events, None) is not None:
                raise ImportArchiveError("Unexpected trailing JSON data.")
        except (ijson.JSONError, StopIteration, UnicodeError) as exc:
            raise ImportArchiveError(f"Invalid JSON in {name!r}.") from exc

    source.seek(0)
    if filename.lower().endswith(".json"):
        yield from parse(source, filename)
        return
    try:
        with zipfile.ZipFile(source) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_FILES:
                raise ImportArchiveError("Too many ZIP entries.")
            size = 0
            for item in infos:
                path = PurePosixPath(item.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts or (item.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ImportArchiveError("Unsafe archive path or symbolic link.")
                size += item.file_size
                if size > MAX_EXPANDED_BYTES:
                    raise ImportArchiveError("Archive expands beyond the 10 GB data limit.")
            for item in infos:
                if item.is_dir():
                    continue
                if not item.filename.lower().endswith(".json"):
                    stats["skipped_non_json_files"] += 1
                    continue
                with archive.open(item) as handle:
                    yield from parse(handle, item.filename)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
        raise ImportArchiveError("Unreadable, encrypted or unsupported ZIP archive.") from exc
