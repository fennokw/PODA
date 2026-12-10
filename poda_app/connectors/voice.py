"""Local-only voice utilities. No remote speech API or passive microphone capture."""
from __future__ import annotations
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from fastapi import APIRouter, HTTPException, File, UploadFile
from pydantic import BaseModel, Field
from ..runtime.db import get_setting, set_setting
from ..brain import provider_dispatch
from ..agent import receipts

router=APIRouter(prefix="/connections/voice",tags=["voice"])
MODEL_KEY="local_whisper_model"
MAX_AUDIO=12*1024*1024

def whisper_binary():
    for path in ("/opt/homebrew/bin/whisper-cli","/usr/local/bin/whisper-cli",shutil.which("whisper-cli")):
        if path and Path(path).is_file() and os.access(path,os.X_OK):
            return str(Path(path).resolve())
    return ""

def status():
    model=get_setting(MODEL_KEY,"")
    return {"speak":sys.platform=="darwin" and Path("/usr/bin/say").is_file(),
            "transcribe":bool(whisper_binary() and model and Path(model).is_file()),
            "model_path":model,"whisper_installed":bool(whisper_binary())}

class Settings(BaseModel):
    model_path: str=Field(default="",max_length=4096)

@router.get("")
def get_status():
    return status()

@router.put("")
def configure(body:Settings):
    raw=body.model_path.strip()
    if not raw:
        set_setting(MODEL_KEY,"")
        return status()
    try:
        path=Path(raw).expanduser().resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in {".bin",".ggml"}:
            raise ValueError("Choose a locally installed Whisper GGML model file.")
    except (OSError,ValueError) as exc:
        raise HTTPException(422,str(exc)) from exc
    set_setting(MODEL_KEY,str(path))
    return status()

class Speech(BaseModel):
    text:str=Field(min_length=1,max_length=16000)

@router.post("/speak")
def speak(req:Speech):
    if not status()["speak"]:
        raise HTTPException(409,"Native macOS speech is not available on this platform.")
    try:
        return speak_text(req.text,direct=True)
    except (OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
        raise HTTPException(409,str(exc)) from exc


def speak_text(text,*,direct=False):
    if not direct:raise PermissionError("Speech requires explicit local UI input")
    if not status()["speak"]:raise RuntimeError("Native macOS speech is unavailable")
    request={"sha256":hashlib.sha256(text.encode()).hexdigest()}
    effect={"binary":"/usr/bin/say","text":request["sha256"]}
    with provider_dispatch.dispatch("voice.speak","local speech",request,effect,direct=True) as rid:
        bound,actual=provider_dispatch.require_effect("voice.speak",mutating=True)
        if bound!=request or actual!=effect or not status()["speak"]:raise PermissionError("Speech input or local capability changed")
        result=subprocess.run(["/usr/bin/say"],input=text,text=True,capture_output=True,timeout=180)
        if result.returncode:raise RuntimeError("The installed macOS voice could not speak this response.")
        receipts.close_receipt(rid,"succeeded","Local speech process exited successfully; audible playback is not independently verified")
        return {"completed":True}

def transcribe_wav(data:bytes,*,direct=False):
    binary=whisper_binary()
    model=get_setting(MODEL_KEY,"")
    if not binary or not model or not Path(model).is_file():
        raise ValueError("Install whisper.cpp locally and select its model in Files & access → Voice.")
    if not data or len(data)>MAX_AUDIO:
        raise ValueError("Choose a WAV file up to 12 MiB.")
    if not direct:raise PermissionError("Transcription requires explicit local UI input")
    request={"sha256":hashlib.sha256(data).hexdigest()}
    effect={"binary":binary,"model":model,"audio":request["sha256"]}
    with provider_dispatch.dispatch("voice.transcribe","local recording",request,effect,direct=True,mutating=False) as rid:
        bound,actual=provider_dispatch.require_effect("voice.transcribe",mutating=False)
        if bound!=request or actual!=effect or whisper_binary()!=binary or get_setting(MODEL_KEY,"")!=model:
            raise PermissionError("Local voice model or recording changed")
        text=_transcribe(data,binary,model)
        receipts.close_receipt(rid,"succeeded","Read back local transcription; transcript not executed or retained in Brain history")
        return text


def _transcribe(data,binary,model):
    request,effect=provider_dispatch.require_effect("voice.transcribe",mutating=False)
    digest=hashlib.sha256(data).hexdigest()
    if request!={"sha256":digest} or effect!={"binary":binary,"model":model,"audio":digest} or binary!=whisper_binary() or model!=get_setting(MODEL_KEY,""):
        raise PermissionError("Transcription materialized input changed")
    with tempfile.TemporaryDirectory(prefix="poda-voice-") as directory:
        root=Path(directory)
        audio=root/"recording.wav"
        audio.write_bytes(data)
        try:
            with wave.open(str(audio),"rb") as source:
                if source.getnchannels() not in (1,2) or source.getsampwidth()!=2 or source.getframerate()!=16000 or source.getnframes()>16000*120:
                    raise ValueError("Use 16 kHz, 16-bit PCM WAV audio of no more than two minutes.")
        except (wave.Error,EOFError) as exc:
            raise ValueError("A valid PCM WAV recording is required.") from exc
        out=root/"transcript"
        result=subprocess.run([binary,"-m",model,"-f",str(audio),"-otxt","-of",str(out),"-nt"],
                              capture_output=True,text=True,timeout=180)
        if result.returncode or not out.with_suffix(".txt").is_file():
            raise RuntimeError("Local whisper.cpp could not transcribe the recording.")
        return out.with_suffix(".txt").read_text(encoding="utf-8").strip()[:30000]

@router.post("/transcribe")
def transcribe(file:UploadFile=File(...)):
    try:
        data=file.file.read(MAX_AUDIO+1)
        text=transcribe_wav(data,direct=True)
    except (ValueError,OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
        raise HTTPException(422,str(exc)) from exc
    finally:
        file.file.close()
    return {"text":text}
