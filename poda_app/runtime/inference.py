"""PODA-owned llama.cpp inference, with private loopback workers and no external model service."""
from __future__ import annotations

import asyncio
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event, Lock
import time
from typing import Any, AsyncIterator, Iterator

import httpx

from . import config, kv_cache, llama_install, model_catalog, response_policy, speculation, inference_state
from .db import get_setting

_DEFAULTS = {"backend": "auto", "cache_k": "auto", "cache_v": "auto", "flash_attention": "auto",
             "speculation": "ngram-simple", "context_limit": 32768, "gpu_layers": -1}


class InferenceError(RuntimeError):
    pass


class ContextOverflow(InferenceError):
    def __init__(self, required, available):
        self.required, self.available = int(required), int(available)
        super().__init__(f"Context capacity exceeded: {self.required} input tokens, {self.available} available. Reduce attached material or increase the System context limit; the model is running.")


def settings() -> dict:
    try:
        saved = json.loads(get_setting("llama_settings", "{}"))
        return _DEFAULTS | saved if isinstance(saved, dict) else dict(_DEFAULTS)
    except (OSError, ValueError, sqlite3.Error):
        return dict(_DEFAULTS)


def _privacy_epoch():
    try:
        return (get_setting("inference_privacy_epoch","0"),get_setting("offline_mode","0"))
    except (RuntimeError,OSError,sqlite3.Error):
        return None


def installed_models(timeout: float = 0) -> list[str]:
    return [item["id"] for item in model_catalog.inventory()]


def tags(timeout: float = 0) -> dict:
    return {"models": [model_catalog.summary(item) | {"name": item["id"]} for item in model_catalog.inventory()]}


def status() -> dict:
    setup = settings()
    backend = setup["backend"]
    binary = llama_install.executable(backend)
    return {"reachable": binary is not None, "models": installed_models(), "version": llama_install.RELEASE if binary else None,
            "provider": "llama.cpp", "backend": backend,
            "error": None if binary else "Install the local llama.cpp runtime in System."}


def model_supports_tools(model: str) -> bool:
    return bool((model_catalog.installed(model) or {}).get("tools"))


def vision_model(preferred: str) -> str | None:
    assigned = get_setting("model_profile_vision")
    candidates = [item["id"] for item in model_catalog.inventory() if item.get("vision")]
    return next((item for item in [assigned, preferred, *candidates] if item in candidates), None)


def reported_slot_context(data):
    if not isinstance(data,list) or len(data)!=1 or not isinstance(data[0],dict):
        return None
    context=data[0].get("n_ctx")
    return context if type(context) is int and context>0 else None


def _port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@dataclass
class Worker:
    model: str
    context: int
    signature: tuple
    speculation: str
    process: subprocess.Popen
    temporary: tempfile.TemporaryDirectory
    url: str
    token: str
    brain_adapter_id: str | None = None
    brain_adapter_sha256: str | None = None
    cache: dict | None = None
    prompt_counts: dict = field(default_factory=dict, repr=False)
    cache_scope: str | None = None
    requested_context: int | None = None
    native_context_reported: bool = False

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def close(self) -> None:
        if self.process.poll() is None:
            if self.process.stdin:
                self.process.stdin.close()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        self.temporary.cleanup()


class Slot:
    def __init__(self, embedding: bool = False):
        self.embedding = embedding
        self.lock = Lock()
        self.worker: Worker | None = None
        self.parked: Worker | None = None

    def stop(self) -> None:
        if self.worker:
            self.worker.close()
            self.worker = None
        if self.parked:
            self.parked.close()
            self.parked = None

    def acquire(self, model: str, context: int, stop: Event | None = None, adapter=None) -> Worker:
        deadline = time.monotonic() + 240
        while not self.lock.acquire(timeout=.2):
            if (stop and stop.is_set()) or time.monotonic() >= deadline:
                raise InferenceError("The local model is busy or the request was stopped.")
        try:
            if stop and stop.is_set():
                raise InferenceError("Inference stopped.")
            return self._ready(model, context, stop, adapter=adapter) if adapter else self._ready(model, context, stop)
        except BaseException:
            self.lock.release()
            raise

    def _ready(self, model: str, context: int, stop: Event | None, adapter=None) -> Worker:
        item = model_catalog.installed(model)
        if not item:
            raise InferenceError(f"Model {model} is missing. Download or import a GGUF in System.")
        if self.embedding != (item["role"] == "embedding"):
            raise InferenceError("The selected model cannot perform this kind of inference.")
        preferences = settings() if not self.embedding else _DEFAULTS
        context = min(preferences["context_limit"], max(1024, int(context)))
        backend = preferences["backend"]
        spec = "none" if self.embedding or item.get("vision") or adapter else speculation.select(item,preferences,context)
        adaptation=None
        if adapter:
            from ..brain import neural
            try:
                adaptation=neural.load(adapter,model)
            except ValueError as exc:
                if self.worker and self.worker.brain_adapter_id==adapter:self.stop()
                raise InferenceError(str(exc)) from exc
            item={**item,"_brain_adapter":adaptation}
        signature = (model, backend, spec, preferences["cache_k"], preferences["cache_v"],
                     preferences["flash_attention"], preferences["gpu_layers"], preferences["context_limit"])
        signature+=(inference_state.file_identity(item.get("path")),inference_state.file_identity(item.get("projector")),llama_install.RELEASE,_privacy_epoch() if not self.embedding else "0")
        if adaptation:
            signature+=(adaptation["id"],adaptation["adapter_sha256"],adaptation["base_sha256"])
        if (self.worker and self.worker.signature == signature and (self.worker.context >= context or self.worker.requested_context == context)
                and self.worker.process.poll() is None):
            return self.worker
        from . import residency
        previous=self.worker
        parked=self.parked
        if (parked and not self.embedding and not adapter and parked.signature==signature
                and (parked.context>=context or parked.requested_context==context) and parked.process.poll() is None):
            self.worker=parked
            self.parked=None
            if previous and previous.process.poll() is None and previous.model!=model and not previous.brain_adapter_id:
                self.parked=previous
            elif previous:
                previous.close()
            return self.worker
        if parked:
            parked.close()
            self.parked=None
        if (previous and not self.embedding and not adapter and previous.model!=model
                and previous.process.poll() is None and not previous.brain_adapter_id
                and previous.signature[-1]==signature[-1] and residency.can_park(item,context,preferences)):
            self.parked=previous
            self.worker=None
        else:
            self.stop()
        binary = llama_install.executable(backend)
        if not binary:
            raise InferenceError("Install PODA’s llama.cpp runtime in System before using a model.")
        # Keep the requested signature even after a successful fallback, so
        # subsequent requests reuse that worker rather than retrying a failed
        # precision on every turn. Explicit cache choices are never downgraded.
        policies = kv_cache.candidates(preferences, item, embedding=self.embedding)
        last_error = None
        for index, policy in enumerate(policies):
            for candidate_spec in dict.fromkeys((spec, "none")):
                if stop and stop.is_set():
                    raise InferenceError("Inference stopped while the model was loading.")
                try:
                    worker = self._spawn(binary, item, context, signature, candidate_spec, policy, stop)
                except InferenceError as exc:
                    last_error = exc
                    continue
                worker.cache = (None if self.embedding else
                                kv_cache.describe(policy, preferences) | {"fallback": index > 0})
                self.worker = worker
                return worker
        if self.parked and not (stop and stop.is_set()):
            # Memory estimates are not guarantees. Retry with the parked
            # worker released rather than repeatedly failing under pressure.
            self.parked.close()
            self.parked=None
            return self._ready(model,context,stop,adapter=adapter)
        raise last_error

    def _spawn(self, binary: Path, item: dict, context: int, signature: tuple, spec: str,
               preferences: dict, stop: Event | None) -> Worker:
        config.ensure_dirs()
        temporary = tempfile.TemporaryDirectory(prefix="poda-llama-", dir=config.DATA_DIR)
        key_path = Path(temporary.name) / "key"
        token = secrets.token_urlsafe(32)
        with os.fdopen(os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as key:
            key.write(token + "\n")
        port = _port()
        gpu = 0 if self.embedding or preferences["backend"] == "cpu" else preferences["gpu_layers"]
        args = [sys.executable, str(Path(__file__).with_name("llama_worker.py")), str(binary), "--host", "127.0.0.1", "--port", str(port), "--api-key-file", str(key_path),
                "--model", str(item["path"]), "--alias", item["id"], "--ctx-size", str(context), "--parallel", "1",
                "--no-webui", "--n-gpu-layers", "all" if gpu == -1 else str(gpu)]
        if self.embedding:
            args += ["--embedding", "--pooling", "mean", "--batch-size", str(context), "--ubatch-size", str(context)]
        else:
            args += ["--jinja", "--metrics", "--flash-attn", preferences["flash_attention"],
                     "--cache-type-k", preferences["cache_k"], "--cache-type-v", preferences["cache_v"],
                     "--spec-type", spec]
            if spec == "ngram-simple":
                args += ["--spec-ngram-simple-size-n", "6", "--spec-ngram-simple-size-m", "12"]
            if item.get("projector"):
                args += ["--mmproj", str(item["projector"])]
        adaptation=item.get("_brain_adapter")
        adapter_path=None
        if adaptation:
            if self.embedding or item.get("vision"):
                temporary.cleanup()
                raise InferenceError("LoRA experiments support text models only")
            try:
                from ..brain import neural
                neural.verify_record(adaptation,item)
                adapter_path=Path(temporary.name)/"adapter.gguf"
                with os.fdopen(os.open(adapter_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as f:
                    f.write(adaptation["artifact"])
                if neural.fingerprint(adapter_path)!=adaptation["adapter_sha256"]:
                    raise ValueError("Materialized adapter fingerprint changed")
                args+=["--lora",str(adapter_path)]
            except BaseException:
                temporary.cleanup()
                raise
        env = {key: os.environ[key] for key in ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR",
                                               "TEMP", "TMP", "TMPDIR", "LANG", "LOCALAPPDATA") if key in os.environ}
        try:
            # Keep prompts and tool arguments out of engine logs.
            process = subprocess.Popen(args, cwd=binary.parent, env=env, stdin=subprocess.PIPE,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW if config.WINDOWS else 0)
        except OSError as exc:
            temporary.cleanup()
            raise InferenceError("PODA could not launch the packaged llama.cpp binary.") from exc
        worker = Worker(item["id"], context, signature, spec, process, temporary, f"http://127.0.0.1:{port}", token)
        try:
            deadline = time.monotonic() + 150
            with httpx.Client(trust_env=False, timeout=1) as client:
                while time.monotonic() < deadline:
                    if stop and stop.is_set():
                        raise InferenceError("Inference stopped while the model was loading.")
                    if process.poll() is not None:
                        raise InferenceError("llama.cpp could not load this GGUF with the selected settings. "
                                             "Check the model and projector, or lower the context and GPU layers in System.")
                    try:
                        if client.get(worker.url + "/health", headers=worker.headers).is_success:
                            if adaptation:
                                loaded=client.get(worker.url+"/lora-adapters",headers=worker.headers)
                                if not loaded.is_success:
                                    raise InferenceError("llama.cpp did not report the loaded adapter")
                                adapters=loaded.json()
                                if not isinstance(adapters,list) or len(adapters)!=1 or float(adapters[0].get("scale",0))!=1 or Path(adapters[0].get("path","")).resolve()!=adapter_path.resolve():
                                    raise InferenceError("LoRA load verification failed")
                                worker.brain_adapter_id=adaptation["id"]
                                worker.brain_adapter_sha256=adaptation["adapter_sha256"]
                                # macOS retains open/mapped model data after unlink.
                                adapter_path.unlink()
                            # The model can clamp the requested allocation.
                            # Treat only a positive native slot report as measured.
                            worker.requested_context=context
                            if not self.embedding:
                                try:
                                    slots=client.get(worker.url+"/slots",headers=worker.headers)
                                    cap=reported_slot_context(slots.json()) if slots.is_success else None
                                    if cap is not None:
                                        worker.context=min(context,cap)
                                        worker.native_context_reported=True
                                except (httpx.HTTPError,ValueError,TypeError):
                                    pass
                            return worker
                    except httpx.TransportError:
                        pass
                    time.sleep(.2)
            raise InferenceError("llama.cpp did not finish loading the model. Try a smaller GGUF or context.")
        except BaseException:
            worker.close()
            raise

    @contextmanager
    def lease(self, model: str, context: int, stop: Event | None = None):
        worker = self.acquire(model, context, stop)
        try:
            yield worker
        finally:
            self.lock.release()


_chat = Slot()
_embed = Slot(embedding=True)


def ps() -> list[dict]:
    return [{"name": worker.model, "context_length": worker.context, "speculation": worker.speculation,
             "native_context_reported": worker.native_context_reported, "requested_context": worker.requested_context,
             "kv_cache": worker.cache}
            for worker in (_chat.worker, _chat.parked, _embed.worker) if worker and worker.process.poll() is None]


def shutdown() -> None:
    from . import inference_bridge
    inference_bridge.stop()
    for slot in (_chat, _embed):
        slot.stop()


def _messages(messages: list[dict]) -> list[dict]:
    pending = deque()
    output = []
    for message_index,message in enumerate(messages):
        current = dict(message)
        if images := current.pop("images", None):
            current["content"] = [{"type": "text", "text": current.get("content") or ""},
                                  *({"type": "image_url", "image_url": {"url": "data:image/png;base64," + image}}
                                    for image in images)]
        if calls := current.get("tool_calls"):
            converted = []
            for call_index,call in enumerate(calls):
                function = dict(call.get("function") or {})
                args = function.get("arguments")
                function["arguments"] = args if isinstance(args, str) else json.dumps(args or {})
                identifier = call.get("id") or "call_" + hashlib.sha256(f"{message_index}:{call_index}:{function.get('name')}".encode()).hexdigest()[:12]
                pending.append(identifier)
                converted.append({"id": identifier, "type": "function", "function": function})
            current["tool_calls"] = converted
        if current.get("role") == "tool" and pending:
            identifier = pending.popleft()
            current.setdefault("tool_call_id", identifier)
        output.append(current)
    return output


def _payload(messages: list[dict], model: str, options: dict, tools: list | None,
             think: bool | None, format: str | dict | None, streaming: bool) -> dict:
    payload = {"messages": _messages(messages), "model": model, "stream": streaming,
               "temperature": options.get("temperature", .1), "max_tokens": options.get("num_predict", 1600)}
    if "seed" in options:payload["seed"]=int(options["seed"])
    payload["cache_prompt"] = bool(options.get("cache_prompt", True))
    if tools:
        payload["tools"] = tools
    if think is not None:
        payload["chat_template_kwargs"] = {"enable_thinking": think}
        if not think:
            payload["reasoning_effort"] = "none"
        elif budget := options.get("reasoning_budget"):
            payload["reasoning_budget_tokens"] = budget
    if format:
        payload["response_format"] = {"type": "json_object", **({"schema": format} if isinstance(format, dict) else {})}
    if streaming:
        payload["stream_options"] = {"include_usage": True}
    return payload


def _raise(response: httpx.Response) -> None:
    if not response.is_success:
        try:
            detail = response.json().get("error", {})
            if isinstance(detail, dict):
                detail = detail.get("message", "")
        except (ValueError, AttributeError):
            detail = ""
        if response.status_code == 400:
            match = re.search(r"request\s*\((\d+)\s*tokens?\)\s*exceeds the available context size\s*\((\d+)\s*tokens?\)", str(detail), re.I)
            if match:
                raise ContextOverflow(*match.groups())
        raise InferenceError(f"llama.cpp HTTP {response.status_code}. {str(detail)[:240]}".strip())


def _count_prompt(worker, payload):
    """Use the actual GGUF template and tokenizer for text, including tool schemas.
    Images consume projector-specific tokens; the server's overflow response
    remains authoritative for multimodal or unsupported templates.
    """
    if any(isinstance(m.get("content"), list) for m in payload["messages"]):
        return None
    fields={k:v for k,v in payload.items() if k in {"messages","tools","chat_template_kwargs"}}
    key=hashlib.sha256(json.dumps(fields,ensure_ascii=False).encode("utf-8")).hexdigest()
    cache=getattr(worker,"prompt_counts",None)
    if cache is not None and key in cache:
        return cache[key]
    try:
        with httpx.Client(trust_env=False, timeout=10) as client:
            formatted = client.post(worker.url+"/apply-template",headers=worker.headers,
                json=fields)
            if not formatted.is_success: return None
            prompt = formatted.json().get("prompt")
            if not isinstance(prompt,str): return None
            counted=client.post(worker.url+"/tokenize",headers=worker.headers,
                json={"content":prompt,"add_special":True,"parse_special":True})
            if not counted.is_success: return None
            tokens=counted.json().get("tokens")
            if not isinstance(tokens,list): return None
            if cache is not None:
                if len(cache)>=64: cache.pop(next(iter(cache)))
                cache[key]=len(tokens)
            return len(tokens)
    except (httpx.HTTPError, ValueError, AttributeError):
        return None


def _next_context(required, output, current, limit):
    # Round up and leave a small template/BOS margin. Do not ignore the
    # user's memory ceiling or silently discard a task/policy/tool arguments.
    target=max(current,int(required)+max(256,int(output))+256)
    return min(int(limit), ((target+4095)//4096)*4096)


def _fit_worker(worker, payload, model, stop=None, required=None):
    """Called only with the chat slot locked; never reruns an external tool."""
    limit=int(settings()["context_limit"])
    count=_count_prompt(worker,payload) if required is None else int(required)
    if count is None: return worker
    if count+256>limit:
        raise ContextOverflow(count,limit)
    target=_next_context(count,payload["max_tokens"],worker.context,limit)
    if count+payload["max_tokens"]+256>worker.context and target>worker.context:
        adapter=getattr(worker,'brain_adapter_id',None)
        worker=_chat._ready(model,target,stop,adapter=adapter) if adapter else _chat._ready(model,target,stop)
    remaining=worker.context-count-128
    if remaining<128:
        raise ContextOverflow(count,worker.context)
    payload["max_tokens"]=min(payload["max_tokens"],remaining)
    return worker


def _retry_worker(worker,payload,model,error,stop=None):
    # A rejected initial HTTP 400 has generated no output and performed no action.
    if error.required+256>int(settings()["context_limit"]):
        raise error
    fresh=_fit_worker(worker,payload,model,stop,required=error.required)
    if fresh.context<=worker.context:
        raise error
    return fresh


def _translate(chunk: dict, *, stream: bool) -> dict:
    choice = (chunk.get("choices") or [{}])[0]
    message = dict(choice.get("delta" if stream else "message") or {})
    if reasoning := message.pop("reasoning_content", None):
        message["thinking"] = reasoning
    calls = []
    for call in message.get("tool_calls") or []:
        function = dict(call.get("function") or {})
        if not stream and isinstance(function.get("arguments"), str):
            try:
                function["arguments"] = json.loads(function["arguments"])
            except ValueError:
                pass
        calls.append({**call, "function": function})
    if calls:
        message["tool_calls"] = calls
    timings = chunk.get("timings") or {}
    usage = chunk.get("usage") or {}
    return {"message": message, "done_reason": choice.get("finish_reason"),
            "eval_count": timings.get("predicted_n", usage.get("completion_tokens", 0)),
            "eval_duration": int((timings.get("predicted_ms") or 0) * 1e6),
            "prompt_eval_count": timings.get("prompt_n", usage.get("prompt_tokens", 0)),
            "prompt_eval_duration": int((timings.get("prompt_ms") or 0) * 1e6),
            "cached_prompt_tokens": timings.get("cache_n", 0)}


def _chunk(line: str) -> dict | None:
    if not line.startswith("data:"):
        return None
    data = line[5:].strip()
    if data == "[DONE]":
        return {"done": True}
    if not data:
        return None
    value = json.loads(data)
    if value.get("error"):
        raise InferenceError("llama.cpp stopped before completing the response.")
    return _translate(value, stream=True)


def _complete_sync(payload: dict, worker: Worker, timeout: float, max_elapsed=None, stop=None) -> Iterator[dict]:
    try:
        with httpx.Client(trust_env=False, timeout=httpx.Timeout(timeout, connect=5)) as client:
            if not payload["stream"]:
                response = client.post(worker.url + "/v1/chat/completions", json=payload, headers=worker.headers)
                _raise(response)
                yield _translate(response.json(), stream=False)
                return
            began = time.monotonic()
            with client.stream("POST", worker.url + "/v1/chat/completions", json=payload, headers=worker.headers) as response:
                if not response.is_success:
                    response.read()
                    _raise(response)
                for line in response.iter_lines():
                    if stop and stop.is_set():
                        raise InferenceError("Tool planning stopped.")
                    if max_elapsed and time.monotonic() - began >= max_elapsed:
                        raise InferenceError("Tool planning reached its time limit.")
                    if part := _chunk(line):
                        yield part
                        if part.get("done"):
                            return
            raise InferenceError("llama.cpp closed the response before completing it.")
    except (httpx.HTTPError, ValueError) as exc:
        raise InferenceError("The local llama.cpp worker stopped responding or returned invalid data.") from exc


def chat(messages: list[dict], model: str, options: dict | None = None, tools=None,
         timeout: float = 600, think=None, format=None, *, streaming=False, max_elapsed=None, stop=None) -> dict:
    options = options or {}
    payload = _payload(messages, model, options, tools, think, format, streaming)
    with _chat.lease(model, options.get("num_ctx", 8192), stop) as worker:
        worker=_fit_worker(worker,payload,model,stop)
        scope=inference_state.prepare(worker,payload,options.get("cache_scope"),_privacy_epoch())
        def pieces_with_retry():
            nonlocal worker
            emitted=False
            try:
                for piece in _complete_sync(payload,worker,timeout,max_elapsed,stop):
                    emitted=True
                    yield piece
            except ContextOverflow as exc:
                if emitted: raise
                worker=_retry_worker(worker,payload,model,exc,stop)
                yield from _complete_sync(payload,worker,timeout,max_elapsed,stop)
        pieces=pieces_with_retry()
        if not streaming:
            result=next(pieces)
            worker.cache_scope=scope
            return result
        text = []
        calls: dict[int, dict] = {}
        final = {}
        for part in pieces:
            if part.get("done"):
                break
            final.update({key: value for key, value in part.items() if key != "message" and value})
            message = part["message"]
            text.append(message.get("content") or "")
            for index, call in enumerate(message.get("tool_calls") or []):
                assembled = calls.setdefault(call.get("index", index), {"type": "function", "function": {"name": "", "arguments": ""}})
                if call.get("id"):
                    assembled["id"] = call["id"]
                for key in ("name", "arguments"):
                    assembled["function"][key] += call["function"].get(key) or ""
        for call in calls.values():
            args = call["function"]["arguments"]
            try:
                call["function"]["arguments"] = json.loads(args) if args else {}
            except ValueError:
                pass
        worker.cache_scope=scope
        return {**final, "message": {"role": "assistant", "content": "".join(text), "tool_calls": list(calls.values())}}


async def _fit_async(fn, *args, stop):
    # A cancelled request must not release the model slot while a resize
    # thread is still mutating the worker.
    job=asyncio.create_task(asyncio.to_thread(fn,*args,stop))
    try:
        return await asyncio.shield(job)
    except asyncio.CancelledError:
        stop.set()
        try:
            await asyncio.shield(job)
        except Exception:
            pass
        raise


async def chat_stream(messages: list[dict], model: str, options: dict | None = None, tools=None,
                      think=None, timeout: float = 900, format=None, brain_adapter=None) -> AsyncIterator[dict]:
    options = options or {}
    stop = Event()
    began=time.perf_counter()
    load = asyncio.create_task(asyncio.to_thread(_chat.acquire, model, options.get("num_ctx", 8192), stop, **({"adapter":brain_adapter} if brain_adapter else {})))
    try:
        worker = await asyncio.shield(load)
    except asyncio.CancelledError:
        stop.set()

        def release_if_acquired(task):
            if not task.cancelled() and task.exception() is None:
                _chat.lock.release()

        load.add_done_callback(release_if_acquired)
        raise
    try:
        acquired=time.perf_counter()
        payload = _payload(messages, model, options, tools, think, format, True)
        worker=await _fit_async(_fit_worker,worker,payload,model,stop=stop)
        scope=inference_state.prepare(worker,payload,options.get("cache_scope"),_privacy_epoch())
        fitted=time.perf_counter()
        terminal = {}
        if getattr(worker,"brain_adapter_id",None):
            yield {"brain_adapter":{"id":worker.brain_adapter_id,"sha256":worker.brain_adapter_sha256,"scale":1.0,"verified_loaded":True}}
        async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(timeout, connect=5)) as client:
            for attempt in range(2):
                try:
                    async with client.stream("POST", worker.url + "/v1/chat/completions", json=payload, headers=worker.headers) as response:
                        if not response.is_success:
                            await response.aread()
                            _raise(response)
                        async for line in response.aiter_lines():
                            if not (part := _chunk(line)):
                                continue
                            if part.get("done"):
                                worker.cache_scope=scope
                                terminal["inference_stages"]={"acquire_ms":round((acquired-began)*1000,2),"fit_ms":round((fitted-acquired)*1000,2),"total_ms":round((time.perf_counter()-began)*1000,2)}
                                yield {**terminal, "message": {}, "done": True, "speculation": worker.speculation, "actual_context":worker.context, "kv_cache":getattr(worker,"cache",None)}
                                return
                            if part.get("done_reason"):
                                terminal["done_reason"] = part["done_reason"]
                            terminal.update({key: value for key, value in part.items() if key != "message" and value})
                            if part["message"]:
                                yield part
                    raise InferenceError("llama.cpp ended the response before completing it.")
                except ContextOverflow as exc:
                    if attempt: raise
                    worker=await _fit_async(_retry_worker,worker,payload,model,exc,stop=stop)
    except httpx.ReadTimeout as exc:
        raise InferenceError("llama.cpp stopped sending progress. Try a smaller model or context.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise InferenceError("PODA lost its connection to the local llama.cpp worker.") from exc
    finally:
        _chat.lock.release()


def embed(texts: list[str], model: str | None = None, timeout: float = 180, *, purpose: str = "search_document") -> list[list[float]]:
    if not texts:
        return []
    name = model or config.EMBED_MODEL
    try:
        with _embed.lease(name, 8192) as worker, httpx.Client(trust_env=False, timeout=timeout) as client:
            response = client.post(worker.url + "/v1/embeddings", headers=worker.headers, json={
                "model": name, "input": [f"{purpose}: {text[:16000]}" for text in texts],
                "encoding_format": "float", "truncate": True,
            })
            _raise(response)
            values = sorted(response.json()["data"], key=lambda item: item["index"])
            if len(values) != len(texts):
                raise InferenceError("llama.cpp returned the wrong number of embeddings.")
            return [entry["embedding"] for entry in values]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise InferenceError("The local embedding worker could not process this text.") from exc


def _spec_metrics(worker: Worker) -> dict[str, int]:
    prefix = "llamacpp:spec_decode_num_"
    try:
        response = httpx.get(worker.url + "/metrics", headers=worker.headers, timeout=2, trust_env=False)
        return {name.removeprefix(prefix).removesuffix("_total"): int(float(value))
                for name, value in (line.split() for line in response.text.splitlines() if line.startswith(prefix))
                if "{" not in name}
    except (httpx.HTTPError, ValueError):
        return {}


def benchmark(model: str, num_ctx: int, prompt: str | None = None, num_predict: int = 200) -> dict[str, Any]:
    began = time.perf_counter()
    payload = _payload([{"role": "user", "content": prompt or "Explain hash collisions in three bullets."}],
                       model, {"num_predict": num_predict, "cache_prompt": False}, None, False, None, True)
    with _chat.lease(model, num_ctx) as worker:
        loaded = time.perf_counter()
        before = _spec_metrics(worker)
        first = None
        final = {}
        for part in _complete_sync(payload, worker, 120):
            if first is None and part.get("message", {}).get("content"):
                first = time.perf_counter()
            final.update({k: v for k, v in part.items() if v})
        after = _spec_metrics(worker)
        count = final.get("eval_count") or 0
        ns = final.get("eval_duration") or 0
        prompt_count = final.get("prompt_eval_count") or 0
        prompt_ns = final.get("prompt_eval_duration") or 0
        return {"model": model, "num_ctx": worker.context, "load_s": round(loaded - began, 2),
                "first_token_s": round(first - began, 2) if first else None, "total_s": round(time.perf_counter() - began, 2),
                "gen_tok_s": round(count * 1e9 / ns, 1) if ns else None,
                "prompt_tok_s": round(prompt_count * 1e9 / prompt_ns, 1) if prompt_ns else None,
                "eval_tokens": count, "memory_bytes": None, "context_reported": worker.context,
                "speculation": worker.speculation, "kv_cache": getattr(worker, "cache", None),
                "cached_prompt_tokens": final.get("cached_prompt_tokens", 0),
                "prompt_tokens": prompt_count,
                "speculative_tokens": {key: max(0, value - before.get(key, 0)) for key, value in after.items()}}


def compare_brain_adapter(model,record,prompt):
    """Actual baseline and adapted generation with identical decoding settings.
    The regular slot is exclusively held; no tools are available in either run.
    """
    from ..brain import neural
    if not _chat.lock.acquire(blocking=False):
        raise InferenceError("The chat model is busy")
    try:
        _chat.stop()
        prefs=settings()
        binary=llama_install.executable(prefs["backend"])
        if not binary:raise InferenceError("Local llama.cpp unavailable")
        item=neural.model_item(model)
        context=min(int(prefs["context_limit"]),2048)
        results=[]
        for adaptation in (None,record):
            worker=None
            began=time.perf_counter()
            try:
                worker=_chat._spawn(binary,{**item,"_brain_adapter":adaptation},context,("brain-eval",secrets.token_hex(8)),"none",prefs,None)
                payload=_payload([{"role":"user","content":prompt}],model,{"temperature":0.,"num_predict":128},None,False,None,False)
                payload["seed"]=42
                count=_count_prompt(worker,payload)
                if count is not None and count+256>context:raise ContextOverflow(count,context)
                response=next(_complete_sync(payload,worker,120))
                results.append({"text":response["message"].get("content",""),"prompt_tokens":response.get("prompt_eval_count"),
                                "output_tokens":response.get("eval_count"),"elapsed_ms":round((time.perf_counter()-began)*1000,2),
                                "verified_loaded":bool(getattr(worker,"brain_adapter_id",None))})
            finally:
                if worker:worker.close()
        return {"baseline":results[0],"adapted":results[1],"output_changed":results[0]["text"]!=results[1]["text"],
                "seed":42,"temperature":0,"base_sha256":record["base_sha256"],"adapter_sha256":record["adapter_sha256"],
                "quality_assessment":"requires user review; difference alone is not improvement"}
    finally:
        _chat.lock.release()

def compare_brain_checkpoint(model,path,metadata,prompt):
    """Identical decoding against original and separate patched GGUF."""
    from ..brain import neural
    if not _chat.lock.acquire(blocking=False):raise InferenceError("The chat model is busy")
    try:
        _chat.stop()
        prefs=settings();binary=llama_install.executable(prefs["backend"])
        if not binary:raise InferenceError("Local llama.cpp unavailable")
        item=neural.model_item(model)
        if neural.fingerprint(item["path"])!=metadata["base_sha256"] or neural.fingerprint(path)!=metadata["edited_sha256"]:
            raise InferenceError("Checkpoint fingerprint changed")
        context=min(int(prefs["context_limit"]),2048);results=[]
        for checkpoint in (item["path"],path,item["path"]):
            worker=None;began=time.perf_counter()
            try:
                worker=_chat._spawn(binary,{**item,"path":str(checkpoint)},context,("brain-patch",secrets.token_hex(8)),"none",prefs,None)
                payload=_payload([{"role":"user","content":prompt}],model,{"temperature":0.,"num_predict":128},None,False,None,False)
                payload["seed"]=42
                count=_count_prompt(worker,payload)
                if count is not None and count+256>context:raise ContextOverflow(count,context)
                # Greedy temperature zero can collapse reported sampler
                # probabilities to a one-hot distribution even if logits moved.
                # Retain a fixed seed and sample from the untruncated predictive
                # distribution so the reported probabilities remain informative.
                payload.update(temperature=1.0, top_k=0, top_p=1.0, min_p=0.0,
                               logprobs=True, top_logprobs=5, cache_prompt=False)
                with httpx.Client(trust_env=False, timeout=120) as client:
                    response=client.post(worker.url+"/v1/chat/completions",headers=worker.headers,json=payload)
                    _raise(response)
                    raw=response.json()
                choice=raw["choices"][0]
                tokens=(choice.get("logprobs") or {}).get("content") or []
                if not tokens or not tokens[0].get("top_logprobs"):
                    raise InferenceError("Runtime returned no measured token likelihoods")
                usage=raw.get("usage") or {}
                results.append({"text":choice["message"].get("content") or "",
                    "first_token_top_logprobs":tokens[0]["top_logprobs"],
                    "prompt_tokens":usage.get("prompt_tokens"),"output_tokens":usage.get("completion_tokens"),
                    "elapsed_ms":round((time.perf_counter()-began)*1000,2)})
            finally:
                if worker:worker.close()
        baseline,patched,restored=results
        def measurements(row):
            return row["text"],row["first_token_top_logprobs"]
        if measurements(baseline)!=measurements(restored):
            raise InferenceError("Reloading the original did not reproduce its baseline")
        return {"baseline":baseline,"patched":patched,"restored":restored,"rollback_verified":True,
          "output_changed":baseline["text"]!=patched["text"],
          "first_token_distribution_changed":baseline["first_token_top_logprobs"]!=patched["first_token_top_logprobs"],
          "seed":42,"temperature":1.0,"top_k":0,"top_p":1.0,"min_p":0.0,"base_sha256":metadata["base_sha256"],"edited_sha256":metadata["edited_sha256"],"deployed":False}
    finally:_chat.lock.release()


def verify_adapter_state(worker,record=None):
    """Require the actual server to report the exact adapter or no adapters."""
    if getattr(worker,"brain_adapter_id",None)!=(record["id"] if record else None):
        raise InferenceError("Exact adapter isolation not verified")
    if getattr(worker,"brain_adapter_sha256",None)!=(record["adapter_sha256"] if record else None):
        raise InferenceError("Loaded adapter fingerprint differs")
    with httpx.Client(trust_env=False,timeout=10) as client:
        response=client.get(worker.url+"/lora-adapters",headers=worker.headers)
        if not response.is_success:raise InferenceError("Local runtime did not report adapter state")
        adapters=response.json()
    if not isinstance(adapters,list) or len(adapters)!=(1 if record else 0):
        raise InferenceError("Unexpected active adapter set")
    if record and (float(adapters[0].get("scale",0))!=1.0 or Path(adapters[0].get("path","")).resolve()!=(Path(worker.temporary.name)/"adapter.gguf").resolve()):
        raise InferenceError("Active adapter path or scale differs")
    return True

def baseline_brain_suite(model,prompts):
    return compare_brain_adapter_suite(model,None,prompts)["baseline"]

def compare_brain_adapter_suite(model,record,prompts,*,reference=None,evidence=None):
    """Frozen baseline and actual GGUF adapter, same seed and decoding, one
    worker per variant. No tools, approvals, external requests or side effects."""
    from ..brain import neural
    if not 1<=len(prompts)<=24:raise ValueError("Invalid suite size")
    if evidence is not None and (len(evidence)!=len(prompts) or
            any(not isinstance(item,str) or len(item)>3500 for item in evidence)):
        raise ValueError("Each prompt requires its own bounded retrieved evidence")
    if not _chat.lock.acquire(blocking=False):raise InferenceError("The chat model is busy")
    began=time.perf_counter()
    try:
        _chat.stop()
        prefs=settings();binary=llama_install.executable(prefs["backend"])
        if not binary:raise InferenceError("Local llama.cpp unavailable")
        item=neural.model_item(model)
        if record:neural.verify_record(record,item)
        if reference and (not record or reference["base_sha256"]!=record["base_sha256"] or reference["model_id"]!=record["model_id"]):raise InferenceError("Reference adapter uses a different checkpoint")
        context=min(int(prefs["context_limit"]),4096)
        groups=[]
        for adaptation in (None,)+((record,) if record else ())+((reference,) if reference else ()):
            worker=None;results=[]
            try:
                worker=_chat._spawn(binary,{**item,"_brain_adapter":adaptation},context,("brain-suite",secrets.token_hex(8)),"none",prefs,None)
                verify_adapter_state(worker,adaptation)
                for prompt in prompts:
                    # Identical production formatting policy; no memory,
                    # example answers, tools, or benchmark-specific hints.
                    messages=response_policy.review_messages(prompt)
                    if evidence is not None and evidence[len(results)]:
                        messages[0]["content"]+="\n"+evidence[len(results)]
                    payload=_payload(messages,model,{"temperature":0.,"num_predict":256,"seed":42,"cache_prompt":False},None,False,None,False)
                    count=_count_prompt(worker,payload)
                    if count is not None and count+384>context:raise ContextOverflow(count,context)
                    response=next(_complete_sync(payload,worker,120))
                    results.append({"text":response["message"].get("content",""),"verified_loaded":bool(getattr(worker,"brain_adapter_id",None)),
                                    "prompt_tokens":response.get("prompt_eval_count"),"output_tokens":response.get("eval_count")})
            finally:
                if worker:worker.close()
            groups.append(results)
        return {"baseline":groups[0],**({"candidate":groups[1]} if record else {}),**({"reference":groups[2]} if reference else {}),"response_policy":response_policy.VERSION,"elapsed_ms":round((time.perf_counter()-began)*1000,2)}
    finally:_chat.lock.release()
