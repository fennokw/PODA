"""Public research boundary: no private recall or connector data becomes a query.

This is a conservative provenance filter, not an anonymity service or a proof
that arbitrary user-supplied text contains no private information. A search
provider sees the permitted query and source IP.
"""
from __future__ import annotations
import re
import unicodedata
from urllib.parse import unquote, urlsplit

_SECRET = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:api[_ -]?key|password|secret|bearer|token|authorization|cookie|session[_-]?id)\s*[:=]|(?:gh[pousr]_|sk-|AKIA)[A-Za-z0-9_-]{12,}|(?:/Users/|/home/|file://|[A-Za-z]:\\\\)|\b\d{3}-\d{2}-\d{4}\b|\b(?:\d[ -]?){13,19}\b|\b[A-Za-z0-9_-]{40,}\b",re.I)
_PRIVATE = re.compile(r"\b(?:my|our|private|confidential)\s+(?:chat|conversation|memory|email|inbox|message|file|document|calendar|password|credential|account|address|phone|repository|repo|notes|transcript|name|client)\b",re.I)
_EXPANSIONS = set("official documentation docs reference tutorial guide current latest version release example examples how to what is comparison compare alternatives public open source research review best support api github library libraries framework frameworks software optimization performance error fix troubleshooting benchmark benchmarks free price pricing overview information search results weather forecast news".split())

def normalize(value):
    return unicodedata.normalize("NFKC",str(value))

def safe_text(value, max_chars=180):
    value=normalize(value).strip()
    if not value or len(value)>max_chars or len(value.split())>24 or any(ord(c)<32 or unicodedata.category(c)=="Cf" for c in value):
        raise PermissionError("Use short, single-line public search terms.")
    decoded=unquote(unquote(value))
    if _SECRET.search(decoded) or _PRIVATE.search(decoded):
        raise PermissionError("Possible private information in outbound search terms.")
    return value

def words(value):
    return set(re.findall(r"[\w]+",normalize(value).casefold()))

def public_url(value):
    value=normalize(value)
    u=urlsplit(value)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.port not in (None,443):
        raise PermissionError("Only public HTTPS URLs without credentials are permitted.")
    if u.fragment:
        value=value.split("#",1)[0]
        u=urlsplit(value)
    decoded=unquote(unquote(u.path+"?"+u.query))
    if _SECRET.search(decoded) or _PRIVATE.search(decoded) or re.search(r"(?:^|[?&])(?:key|token|auth|signature|sig|session|password|code|email|access_token|x-amz-[^=]+)=",decoded,re.I):
        raise PermissionError("Private or signed URL rejected.")
    if len(value)>1800 or any(ord(c)<32 for c in decoded):
        raise PermissionError("URL rejected by privacy policy.")
    return value

class ResearchScope:
    """Per-plan authorization. Sources are explicit user links or returned by
    public discovery. Untrusted result text never adds search vocabulary."""
    def __init__(self, message):
        self.vocabulary=words(message)|_EXPANSIONS
        self.urls=set()
        for value in re.findall(r"https://[^\s<>\]\"']+",message):
            try:
                self.urls.add(public_url(value.rstrip(".,);")))
            except (ValueError,PermissionError):
                pass

    def validate(self,name,args):
        if name in {"web_search","web_weather"}:
            field="query" if name=="web_search" else "city"
            value=safe_text(args.get(field,""))
            if not words(value)<=self.vocabulary:
                raise PermissionError("Search contains terms not supplied in the current request. Reformulate using public words from the request; never send private recalled context.")
            args[field]=value
        elif name=="web_read":
            url=public_url(args.get("url",""))
            if url not in self.urls:
                raise PermissionError("Open a URL supplied in the current request or returned by public search first.")
            args["url"]=url
        return args

    def record(self,name,payload):
        if name not in {"web_search","web_read"} or not isinstance(payload,dict):
            return
        for item in payload.get("results",[]) or []:
            try:
                self.urls.add(public_url(item.get("url","")))
            except (ValueError,PermissionError,AttributeError):
                continue
        if name=="web_read" and payload.get("url"):
            try:
                self.urls.add(public_url(payload["url"]))
            except (ValueError,PermissionError):
                pass
