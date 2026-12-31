"""Clean-core grounded web search (Gemini Google Search grounding + DuckDuckGo HTML + Wikipedia API)."""

from __future__ import annotations

from html.parser import HTMLParser
import json
import os
import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen

GROUNDING_NOTE = (
    "Grounded search results returned. Cite ONLY facts supported by these returned sources/URLs; "
    "if a detail is missing or uncertain, state that clearly instead of guessing."
)

_USER_AGENT = "FiguresDesktopCompanion/1.0 (+local research helper)"
_TAG_RE = re.compile(r"<[^>]+>")


def _resolve_gemini_api_key(config: Optional[Dict[str, Any]] = None) -> str:
    cfg = config if isinstance(config, dict) else {}
    for key_name in ("gemini_api_key", "GEMINI_API_KEY"):
        val = str(cfg.get(key_name) or "").strip()
        if val:
            return val
    return str(os.environ.get("GEMINI_API_KEY") or "").strip()


def _resolve_gemini_search_model(config: Optional[Dict[str, Any]] = None) -> str:
    cfg = config if isinstance(config, dict) else {}
    for k in ("companion_search_model", "companion_general_model", "gemini_model"):
        cand = str(cfg.get(k) or "").strip()
        if cand and "gemini" in cand.lower() and "gemma" not in cand.lower():
            return cand
    return "gemini-2.5-flash"


def _dedupe_sources(raw_sources: List[Dict[str, str]], max_items: int = 8) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    for src in raw_sources:
        if not isinstance(src, dict):
            continue
        url = str(src.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        title = str(src.get("title") or url).strip()
        out.append({"title": title[:140], "url": url})
        if len(out) >= max_items:
            break
    return out


class _DuckDuckGoHTMLParser(HTMLParser):
    """Lightweight stdlib HTML parser for https://html.duckduckgo.com/html/ results."""

    def __init__(self) -> None:
        super().__init__()
        self.results: List[Dict[str, str]] = []
        self._in_title_a = False
        self._in_snippet = False
        self._cur_url = ""
        self._cur_title: List[str] = []
        self._cur_snippet: List[str] = []

    @staticmethod
    def _unwrap_ddg_url(href: str) -> str:
        raw = str(href or "").strip()
        if not raw:
            return ""
        if raw.startswith("//"):
            raw = "https:" + raw
        parsed = urlparse(raw)
        if "duckduckgo.com" in parsed.netloc.lower() and parsed.path.startswith("/l/"):
            qs = parse_qs(parsed.query)
            if qs.get("uddg"):
                return str(qs["uddg"][0]).strip()
        return raw

    def _flush_pending(self) -> None:
        title = " ".join("".join(self._cur_title).split())
        snippet = " ".join("".join(self._cur_snippet).split())
        url = self._cur_url
        if url and title:
            self.results.append({"title": title[:160], "url": url, "snippet": snippet[:320]})
        self._cur_url = ""
        self._cur_title = []
        self._cur_snippet = []

    def handle_starttag(self, tag: str, attrs: List[tuple[str, Optional[str]]]) -> None:
        attr_d = {k.lower(): (v or "") for k, v in attrs}
        cls = attr_d.get("class", "")
        if tag == "a" and "result__a" in cls:
            if self._cur_url and self._cur_title:
                self._flush_pending()
            self._in_title_a = True
            self._cur_url = self._unwrap_ddg_url(attr_d.get("href", ""))
            self._cur_title = []
            self._cur_snippet = []
        elif tag in ("a", "div", "span") and "result__snippet" in cls:
            self._in_snippet = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title_a:
            self._in_title_a = False
        elif tag in ("a", "div", "span") and self._in_snippet:
            self._in_snippet = False
            if self._cur_url and self._cur_title:
                self._flush_pending()

    def handle_data(self, data: str) -> None:
        if self._in_title_a:
            self._cur_title.append(data)
        elif self._in_snippet:
            self._cur_snippet.append(data)

    def close(self) -> None:
        super().close()
        if self._cur_url and self._cur_title:
            self._flush_pending()


def search_with_gemini_grounding(
    query: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
    timeout: int = 25,
    generate_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run Gemini generateContent with Google Search grounding enabled."""
    clean_q = str(query or "").strip()[:300]
    if not clean_q:
        return {"ok": False, "error": "Query cannot be empty."}
    if not str(api_key or "").strip():
        return {"ok": False, "error": "No Gemini API key configured for Google Search grounding."}
    try:
        fn = generate_fn
        if fn is None:
            from shared.ai_lab.providers import gemini_generate_content

            fn = gemini_generate_content
        resp = fn(
            api_key=api_key,
            model=model,
            system_prompt=(
                "Answer concisely using ONLY verified facts from Google Search grounding results. "
                "If sources disagree or omit a detail, say so plainly."
            ),
            parts=[{"text": f"Search and summarize key factual findings for: {clean_q}"}],
            temperature=0.1,
            max_tokens=1024,
            timeout=timeout,
            enable_google_search=True,
        )
    except Exception as exc:
        return {"ok": False, "error": f"Gemini grounding failed: {str(exc)[:220]}"}

    sources = _dedupe_sources(list(resp.get("grounding_sources") or ()), max_items=10)
    search_queries = [str(q).strip() for q in (resp.get("search_queries") or ()) if str(q).strip()]
    summary = str(resp.get("text") or "").strip()
    return {
        "ok": True,
        "backend": "gemini_google_search",
        "query": clean_q,
        "summary": summary[:2500],
        "results": [],
        "sources": sources,
        "search_queries": search_queries,
        "grounding_note": GROUNDING_NOTE,
    }


def search_duckduckgo_html(
    query: str,
    max_results: int = 6,
    timeout: int = 12,
    opener: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Query DuckDuckGo's lightweight HTML endpoint via stdlib urllib (zero API key)."""
    clean_q = str(query or "").strip()[:300]
    if not clean_q:
        return {"ok": False, "error": "Query cannot be empty."}
    cap = max(1, min(10, int(max_results or 6)))
    body = urlencode({"q": clean_q}).encode("utf-8")
    req = Request(
        "https://html.duckduckgo.com/html/",
        data=body,
        headers={
            "User-Agent": _USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    open_fn = opener or urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            raw_html = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        return {"ok": False, "error": f"DuckDuckGo search failed: {str(exc)[:200]}"}

    parser = _DuckDuckGoHTMLParser()
    parser.feed(raw_html)
    parser.close()
    items = parser.results[:cap]
    sources = _dedupe_sources([{"title": it["title"], "url": it["url"]} for it in items], max_items=cap)
    summary = "\n".join(
        f"- {it['title']}: {it['snippet']}" if it.get("snippet") else f"- {it['title']}"
        for it in items
    )
    return {
        "ok": True,
        "backend": "duckduckgo_html",
        "query": clean_q,
        "summary": summary[:2500],
        "results": items,
        "sources": sources,
        "search_queries": [clean_q],
        "grounding_note": GROUNDING_NOTE,
    }


def search_wikipedia_api(
    query: str,
    max_results: int = 4,
    timeout: int = 10,
    opener: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Query Wikipedia's public MediaWiki search API via stdlib urllib."""
    clean_q = str(query or "").strip()[:300]
    if not clean_q:
        return {"ok": False, "error": "Query cannot be empty."}
    cap = max(1, min(10, int(max_results or 4)))
    qs = urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": clean_q,
            "format": "json",
            "srlimit": str(cap),
        }
    )
    req = Request(
        f"https://en.wikipedia.org/w/api.php?{qs}",
        headers={"User-Agent": _USER_AGENT},
        method="GET",
    )
    open_fn = opener or urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        return {"ok": False, "error": f"Wikipedia search failed: {str(exc)[:200]}"}

    raw_hits = ((doc.get("query") or {}).get("search")) or []
    items: List[Dict[str, str]] = []
    for hit in raw_hits[:cap]:
        if not isinstance(hit, dict):
            continue
        title = str(hit.get("title") or "").strip()
        if not title:
            continue
        snippet = _TAG_RE.sub("", str(hit.get("snippet") or "")).strip()
        url = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
        items.append({"title": title, "url": url, "snippet": snippet[:320]})
    sources = _dedupe_sources([{"title": it["title"], "url": it["url"]} for it in items], max_items=cap)
    summary = "\n".join(
        f"- {it['title']}: {it['snippet']}" if it.get("snippet") else f"- {it['title']}"
        for it in items
    )
    return {
        "ok": True,
        "backend": "wikipedia_api",
        "query": clean_q,
        "summary": summary[:2500],
        "results": items,
        "sources": sources,
        "search_queries": [clean_q],
        "grounding_note": GROUNDING_NOTE,
    }


def grounded_web_search(
    query: str,
    mode: str = "auto",
    max_results: int = 6,
    config: Optional[Dict[str, Any]] = None,
    gemini_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    ddg_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    wiki_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run grounded web search with automatic fallback across Gemini, DuckDuckGo HTML & Wikipedia."""
    clean_q = str(query or "").strip()[:300]
    if not clean_q:
        return {"ok": False, "error": "Search query cannot be empty."}
    clean_mode = str(mode or "auto").strip().lower()
    if clean_mode not in ("auto", "gemini", "web", "wiki"):
        clean_mode = "auto"
    cap = max(1, min(10, int(max_results or 6)))

    g_call = gemini_fn or search_with_gemini_grounding
    d_call = ddg_fn or search_duckduckgo_html
    w_call = wiki_fn or search_wikipedia_api
    api_key = _resolve_gemini_api_key(config)
    g_model = _resolve_gemini_search_model(config)

    if clean_mode == "gemini":
        if not api_key:
            return {"ok": False, "error": "Gemini API key missing; cannot run mode='gemini'."}
        return g_call(query=clean_q, api_key=api_key, model=g_model)

    if clean_mode == "wiki":
        return w_call(query=clean_q, max_results=cap)

    if clean_mode == "web":
        ddg_res = d_call(query=clean_q, max_results=cap)
        if ddg_res.get("ok") and (ddg_res.get("sources") or ddg_res.get("results")):
            return ddg_res
        wiki_res = w_call(query=clean_q, max_results=min(cap, 4))
        if wiki_res.get("ok") and (wiki_res.get("sources") or wiki_res.get("results")):
            return wiki_res
        return ddg_res if not wiki_res.get("ok") else wiki_res

    # mode == "auto"
    last_err = ""
    if api_key:
        g_res = g_call(query=clean_q, api_key=api_key, model=g_model)
        if g_res.get("ok") and g_res.get("sources"):
            return g_res
        if not g_res.get("ok"):
            last_err = str(g_res.get("error") or "")

    ddg_res = d_call(query=clean_q, max_results=cap)
    if ddg_res.get("ok") and (ddg_res.get("sources") or ddg_res.get("results")):
        return ddg_res
    if not ddg_res.get("ok") and not last_err:
        last_err = str(ddg_res.get("error") or "")

    wiki_res = w_call(query=clean_q, max_results=min(cap, 4))
    if wiki_res.get("ok"):
        return wiki_res
    return {
        "ok": False,
        "backend": "none",
        "query": clean_q,
        "summary": "",
        "results": [],
        "sources": [],
        "search_queries": [clean_q],
        "grounding_note": GROUNDING_NOTE,
        "error": last_err or str(wiki_res.get("error") or "All grounded search backends failed."),
    }
