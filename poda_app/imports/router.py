"""Bounded local uploads. The normal browser path spools the archive only once."""
import hashlib
import asyncio
import errno
import sqlite3
from threading import Event
import tempfile

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartException, MultiPartParser

from ..runtime import config, db
from . import archive
from .service import history, import_file

router = APIRouter(prefix="/imports", tags=["imports"])
_DATABASE_ERRORS = (sqlite3.DatabaseError,) + ((db._sqlcipher.DatabaseError,) if db._sqlcipher else ())


@router.get("/history")
def import_history():
    return {"imports": history()}


def validate_name(name):
    if not name.lower().endswith((".zip", ".json")):
        raise HTTPException(400, "Select a ChatGPT or Claude ZIP or JSON export.")
    return name


@router.post("/llm-export")
async def import_llm_export(request: Request, filename: str = "export.zip", apply_profile: bool = True):
    multipart = request.headers.get("content-type", "").lower().startswith("multipart/form-data")
    limit = archive.MAX_ARCHIVE_BYTES
    wire_limit = limit + (64 * 1024 if multipart else 0)
    declared = request.headers.get("content-length")
    if declared and declared.isdecimal() and int(declared) > wire_limit:
        raise HTTPException(413, "Exports can be up to 10 GB.")
    async def chunks():
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > wire_limit:
                # Starlette closes partial multipart uploads on MultiPartException.
                raise MultiPartException("Exports can be up to 10 GB.")
            yield chunk
    async def process(source, name, personalization, fingerprint=None):
        cancelled = Event()
        pending = asyncio.create_task(run_in_threadpool(import_file, source, name, personalization, fingerprint, cancelled))
        try:
            while not pending.done():
                if await request.is_disconnected():
                    cancelled.set()
                await asyncio.wait({pending}, timeout=.2)
            return await pending
        except asyncio.CancelledError:
            cancelled.set()
            # Do not close the spooled source while the worker still owns it.
            await asyncio.shield(pending)
            raise
    try:
        if multipart:
            parser = MultiPartParser(request.headers, chunks(), max_files=1, max_fields=2)
            form = await parser.parse()
            try:
                upload = form.get("file")
                if not hasattr(upload, "file"):
                    raise HTTPException(400, "Select an export file.")
                if upload.size is None or upload.size > limit:
                    raise HTTPException(413, "Exports can be up to 10 GB.")
                return await process(upload.file, validate_name(upload.filename or ""),
                                     str(form.get("apply_profile","true")).lower() == "true")
            finally:
                await form.close()
        validate_name(filename)
        config.ensure_dirs()
        with tempfile.TemporaryFile(dir=config.DATA_DIR) as source:
            digest = hashlib.sha256()
            async for chunk in chunks():
                await run_in_threadpool(source.write, chunk)
                digest.update(chunk)
            return await process(source,filename,apply_profile,digest.hexdigest())
    except OSError as exc:
        if exc.errno in (errno.ENOSPC, errno.EDQUOT):
            raise HTTPException(507, "Insufficient local disk space to import. No partial import was committed.") from exc
        raise
    except _DATABASE_ERRORS as exc:
        # SQLCipher and stdlib SQLite can report SQLITE_FULL rather than an
        # OS-level ENOSPC. The service's transaction has already rolled back.
        if (getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL
                or str(exc).strip().lower() == "database or disk is full"):
            raise HTTPException(507, "Insufficient local database space to import. No partial import was committed.") from exc
        raise
    except MultiPartException as exc:
        raise HTTPException(413 if "10 GB" in exc.message else 400, exc.message) from exc
    except archive.ImportArchiveError as exc:
        raise HTTPException(400, str(exc)) from exc
