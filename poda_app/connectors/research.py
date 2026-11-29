"""Public-web evidence tools. Connections never carry a browser login."""
from __future__ import annotations

import http.client
import ipaddress
import io
import re
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import quote, urlencode, urljoin, urlsplit

from ..runtime.db import get_setting
from ..security import egress, keychain

SEARCH_SERVICE = "PODA.Public.Search"
SEARCH_ACCOUNT = "brave"
MAX_BYTES = 2_000_000


def status():
    return {"enabled": get_setting("public_web") == "true", "search": get_setting("brave_search") == "true",
            "automatic": get_setting("automatic_public_web", "true") == "true"}


_NO_WEB = re.compile(r"\b(?:no web|without (?:using |accessing )?(?:the )?(?:web|internet)|(?:do not|don't|never) (?:browse|search (?:the )?(?:web|internet)|use (?:the )?(?:web|internet))|offline only|use only (?:the |my )?(?:attached|uploaded|provided|supplied))\b", re.I)
_EXPLICIT_WEB = re.compile(r"https://|\b(?:look up|search (?:the web|online|the internet)|browse|web research|research online|use (?:the )?(?:web|internet))\b",re.I)
_AUTO_WEB = re.compile(r"\b(?:weather|forecast|temperature today|news|latest|current|up.to.date|recent (?:release|development|news|version)|as of today|price|pricing|stock price|exchange rate|who is the (?:current|new)|opening hours|open now|research|brainstorm|compare|recommend|alternatives|find (?:a|an|some|the|out)|look into|look for|documentation|github repos?|source code|open.source|cite sources?|verify|fact.check|search|which (?:tools?|libraries|frameworks|models|products))\b",re.I)
_PRIVATE_ONLY = re.compile(r"\b(?:my|our|this) (?:inbox|e-?mails?|calendar|messages|schedule|tasks|files|homework|notes|memory|memories)\b",re.I)


def permits_web(message, *, explicit_plugin=False):
    if _NO_WEB.search(message or ""):
        return False
    state = status()
    return bool(state["enabled"] and not egress.offline_mode() and
                (explicit_plugin or _EXPLICIT_WEB.search(message or "") or state.get("automatic", True)))


def should_plan(message, *, explicit_plugin=False):
    if not permits_web(message, explicit_plugin=explicit_plugin):
        return False
    if explicit_plugin or _EXPLICIT_WEB.search(message or ""):
        return True
    if _PRIVATE_ONLY.search(message or "") and not re.search(r"\b(?:research|web|online|public|weather|github|brainstorm)\b",message,re.I):
        return False
    return bool(_AUTO_WEB.search(message or "") or
                re.match(r"^\s*(?:who|where|when|which|what|how much|how many)\b",message or "",re.I)
                and len((message or "").split())>=4)


def public_query(query):
    """Reject obvious secrets and private account identifiers before egress."""
    if not isinstance(query,str) or not query.strip() or len(query)>500:
        raise ValueError("Use a short public search query (1–500 characters).")
    if re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:api[_ -]?key|password|secret|bearer|token)\s*[:=]|(?:gh[pousr]_|sk-)[A-Za-z0-9_-]{12,}|(?:/Users/|/home/|file://)",query,re.I):
        raise PermissionError("The search query contains a private identifier, credential, or local path. Use public terms only.")
    return query.strip()


def _ok(body, verification):
    return {"ok": True, "result": body, "verification": verification}


def search(query, limit=5):
    query = public_query(query)
    state = status()
    if not state["enabled"] or not state["search"]:
        raise PermissionError("Configure public web search in Files & access.")
    key = keychain.keychain_get(SEARCH_SERVICE, SEARCH_ACCOUNT)
    if not key:
        raise PermissionError("Reconnect the saved search API key.")
    response = egress.guarded_request("brave_search", "GET",
        "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": query, "count": limit}),
        headers={"Accept": "application/json", "X-Subscription-Token": key}, timeout=12,
        purpose="User-requested public web search")
    if not response.ok:
        raise RuntimeError(f"The search provider returned HTTP {response.status_code}.")
    items = response.json().get("web", {}).get("results") or []
    return _ok({"query": query, "results": [{"title": e.get("title", "")[:180], "url": e.get("url", ""),
                                             "snippet": e.get("description", "")[:370]} for e in items[:limit]]},
               "Read results from the configured search provider. Open sources to verify what they say.")


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title = ""
        self.in_title = False
        self.ignore = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg"}:
            self.ignore += 1
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg"}:
            self.ignore = max(0, self.ignore - 1)
        if tag == "title":
            self.in_title = False

    def handle_data(self, text):
        if self.ignore:
            return
        value = " ".join(text.split())
        if not value:
            return
        if self.in_title:
            self.title += value
        if len(self.parts) < 12000:
            self.parts.append(value)


def _address(host):
    ips = [item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    addresses = [ipaddress.ip_address(ip) for ip in ips]
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in addresses):
        raise ValueError("The URL must resolve exclusively to public internet addresses.")
    return ips[0]


def _download(url):
    current = url
    deadline = time.monotonic() + 18
    for _ in range(4):
        u = urlsplit(current)
        if (u.scheme != "https" or not u.hostname or u.port not in {None, 443}
                or u.username or u.password or len(current) > 3000 or len(u.hostname) > 253):
            raise ValueError("Use a public HTTPS URL without login information or a custom port.")
        host = u.hostname.encode("idna").decode("ascii")
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
            raise ValueError("Use a public hostname.")
        address = _address(host)
        timeout = min(8, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError("The page read timed out.")
        connection = http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())
        # TLS still uses the original hostname for certificate validation and SNI.
        # The socket connects to the validated address; it never resolves it again.
        connection._create_connection = lambda addr, timeout, source_address: socket.create_connection(
            (address, addr[1]), timeout, source_address)
        try:
            path = quote(u.path or "/", safe="/%:@!$&'()*+,;=-._~")
            query = quote(u.query, safe="%=&/?+:@!$'()*,-._~;")
            connection.request("GET", path + ("?" + query if query else ""), headers={
                "User-Agent": "PODA Public Web Reader", "Accept": "text/html, text/plain, application/pdf",
                "Accept-Encoding": "identity",
            })
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not location:
                    raise ValueError("The server returned a redirect without a destination.")
                current = urljoin(current, location)
                continue
            if response.status != 200:
                raise RuntimeError(f"The public page returned HTTP {response.status}.")
            kind = (response.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
            if kind not in {"text/html", "application/xhtml+xml", "text/plain", "application/pdf"}:
                raise ValueError("Only public HTML, plain text, and PDF sources are supported.")
            blocks = []
            size = 0
            while time.monotonic() < deadline:
                block = response.read1(min(65536, MAX_BYTES + 1 - size))
                if not block:
                    return current, kind, b"".join(blocks)
                blocks.append(block)
                size += len(block)
                if size > MAX_BYTES:
                    raise ValueError("The public source exceeds the reader's 2 MB limit.")
            raise TimeoutError("The page read timed out.")
        finally:
            connection.close()
    raise ValueError("The source has too many redirects.")


def read(url, topic=""):
    if not status()["enabled"] or egress.offline_mode():
        raise PermissionError("Enable public web reading in Files & access and turn off offline mode.")
    started = time.perf_counter()
    fetched, kind, raw = _download(url)
    egress._log("public_web", "GET", urlsplit(fetched).hostname, "/",
                200, 0, len(raw), "Read a public source", int((time.perf_counter()-started)*1000), False)
    title = ""
    if kind == "application/pdf":
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(raw))
        text = "\n".join(f"Page {i+1}: {page.extract_text()}" for i, page in enumerate(pdf.pages[:20]))
        title = str((pdf.metadata or {}).get("/Title", ""))[:220]
    elif kind in {"text/html", "application/xhtml+xml"}:
        page = _Page()
        page.feed(raw.decode("utf-8", errors="replace"))
        title = page.title[:220]
        text = "\n".join(page.parts)
    else:
        text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        raise ValueError("The source did not contain extractable text.")
    words = set(re.findall(r"[a-z0-9]{4,}", topic.lower()))
    passages = re.findall(r"[\s\S]{1,900}", text)
    if words:
        passages = sorted(passages, key=lambda line: -len(words.intersection(re.findall(r"[a-z0-9]{4,}", line.lower()))))
    return _ok({"url": fetched, "title": title, "excerpt": "\n\n".join(passages[:4]),
                "truncated": len(passages) > 4}, "Retrieved and extracted text from the public source.")


def weather(city: str, days: int = 3):
    """Real public forecast, without requiring a Brave key or transmitting location implicitly."""
    city = public_query(city)
    if not status()["enabled"] or egress.offline_mode():
        raise PermissionError("Enable public web access and turn off Offline Mode first.")
    if len(city)>120 or not 1<=days<=7:
        raise ValueError("Provide a public city name and one to seven forecast days.")
    geo = egress.guarded_request("public_weather_geo","GET",
        "https://geocoding-api.open-meteo.com/v1/search?"+urlencode({"name":city,"count":5,"language":"en","format":"json"}),
        timeout=12,purpose="User-requested public weather location")
    geo.raise_for_status()
    options=geo.json().get("results") or []
    if not options:
        raise ValueError("No matching city was found.")
    # The first result is provider-ranked; disclose the resolved place rather
    # than silently claiming the intended city was uniquely identified.
    place=options[0]
    params={"latitude":place["latitude"],"longitude":place["longitude"],"timezone":"auto",
            "forecast_days":days,"temperature_unit":"fahrenheit",
            "daily":"weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
            "wind_speed_unit":"mph"}
    response=egress.guarded_request("public_weather_forecast","GET",
        "https://api.open-meteo.com/v1/forecast?"+urlencode(params),timeout=12,
        purpose="User-requested public weather forecast")
    response.raise_for_status()
    data=response.json()
    return _ok({"source":"Open-Meteo","url":"https://open-meteo.com/","resolved_place":
                {k:place.get(k) for k in ("name","admin1","country","latitude","longitude")},
                "timezone":data.get("timezone"),"units":data.get("daily_units"),"daily":data.get("daily"),
                "other_matches":[{k:p.get(k) for k in ("name","admin1","country")} for p in options[1:]]},
               "Retrieved the provider-ranked location and live forecast. Verify ambiguous place names.")
