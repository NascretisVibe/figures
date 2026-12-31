"""Multi-provider LLM and embedding HTTP client (pure Python stdlib)."""

import base64
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

GEMINI_TTS_MODELS = ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts")
GEMINI_TTS_VOICES = (
    "Kore",
    "Puck",
    "Zephyr",
    "Fenrir",
    "Aoede",
    "Leda",
    "Orus",
    "Charon",
    "Autonoe",
    "Callirrhoe",
    "Enceladus",
    "Iapetus",
    "Umbriel",
    "Algieba",
    "Despina",
    "Erinome",
    "Algenib",
    "Rasalgethi",
    "Laomedeia",
    "Achernar",
    "Alnilam",
    "Schedar",
    "Gacrux",
    "Pulcherrima",
    "Achird",
    "Zubenelgenubi",
    "Vindemiatrix",
    "Sadachbia",
    "Sadaltager",
    "Sulafat",
)

_THINK_TAG_RE = re.compile(
    r"<(think|thought)\b[^>]*>(.*?)</\1>",
    re.IGNORECASE | re.DOTALL,
)


class ProviderError(RuntimeError):
    """Raised when an API call fails or returns an invalid response."""


def strip_thinking(text):
    """Strip <think>/<thought> blocks and return (clean_text, extracted_thinking)."""
    if not text:
        return "", ""
    thoughts = []

    def _collect(match):
        body = (match.group(2) or "").strip()
        if body:
            thoughts.append(body)
        return ""

    clean = _THINK_TAG_RE.sub(_collect, text)
    # Also handle an unclosed leading thinking tag if output truncated mid-thought
    unclosed = re.match(r"^\s*<(think|thought)\b[^>]*>(.*)$", clean, re.IGNORECASE | re.DOTALL)
    if unclosed:
        body = (unclosed.group(2) or "").strip()
        if body:
            thoughts.append(body)
        clean = ""
    return clean.strip(), "\n\n".join(thoughts).strip()


def extract_json_block(text):
    """Extract a JSON object or array from raw, fenced, or prose-wrapped text."""
    clean, _ = strip_thinking(text or "")
    candidate = clean.strip()
    if not candidate:
        raise ValueError("Empty response text")

    # 1. Direct parse
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    # 2. Fenced code block ```json ... ``` or ``` ... ```
    for fence_match in re.finditer(
        r"```(?:json)?\s*([\s\S]*?)```", candidate, re.IGNORECASE
    ):
        snippet = fence_match.group(1).strip()
        if not snippet:
            continue
        try:
            return json.loads(snippet)
        except json.JSONDecodeError:
            pass

    # 3. First balanced {...} or [...]
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(candidate):
        if ch in "{[":
            try:
                obj, _ = decoder.raw_decode(candidate[idx:])
                return obj
            except json.JSONDecodeError:
                continue

    raise ValueError("Could not extract valid JSON from response")


def _http_json(url, method="GET", payload=None, headers=None, timeout=45):
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json; charset=utf-8")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        detail = body
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, dict):
                    detail = err.get("message") or body
                elif err:
                    detail = str(err)
        except Exception:
            pass
        # Never leak URL query params (like ?key=...) in exception messages.
        safe_detail = (detail or exc.reason or f"HTTP {exc.code}").strip()
        raise ProviderError(f"HTTP {exc.code}: {safe_detail[:400]}") from None
    except urllib.error.URLError as exc:
        raise ProviderError(f"Network error: {exc.reason}") from None
    except TimeoutError:
        raise ProviderError(f"Request timed out after {timeout}s") from None


def _gemini_model_path(model):
    m = (model or "").strip()
    if m.startswith("models/"):
        m = m[len("models/") :]
    # Seamless migration alias: gemini-4-helium -> gemini-helium
    if m == "gemini-4-helium":
        m = "gemini-helium"
    return f"models/{m}"


def normalize_deepseek_thinking_payload(thinking_level=None):
    """Map thinking_level to DeepSeek API payload safely.

    DeepSeek enables high CoT by default and silently maps 'medium' -> 'high'
    (and 'xhigh' -> 'high', 'ultra' -> 'max'). Always disable thinking with
    {"thinking": {"type": "disabled"}} rather than reasoning_effort='none',
    and clamp 'medium' -> 'low' so users never pay unexpected high CoT costs.
    """
    lvl = str(thinking_level or "").strip().lower()
    if lvl in ("", "auto", "none", "off", "disabled", "minimal"):
        return {"thinking": {"type": "disabled"}}
    if lvl in ("low", "medium"):
        return {"thinking": {"type": "enabled"}, "reasoning_effort": "low"}
    if lvl == "high":
        return {"thinking": {"type": "enabled"}, "reasoning_effort": "high"}
    if lvl in ("xhigh", "max"):
        return {"thinking": {"type": "enabled"}, "reasoning_effort": "max"}
    return {"thinking": {"type": "disabled"}}


def _normalize_gemini_thinking_level(model, thinking_level=None):
    """Return a Gemini thinkingLevel string, or None when omitted/unsupported."""
    lvl = str(thinking_level or "").strip().lower()
    if not lvl or lvl == "auto":
        return None
    m_low = str(model or "").strip().lower().split("/")[-1]
    if m_low.startswith("gemma") or "nano-banana" in m_low or "tts" in m_low:
        return None
    if lvl in ("none", "off", "disabled"):
        return "minimal"
    if lvl == "max":
        return "xhigh"
    if lvl in ("minimal", "low", "medium", "high", "xhigh"):
        return lvl
    return None


def _gemini_generate_content(
    api_key,
    model,
    system_prompt,
    parts,
    temperature=0.2,
    max_tokens=1024,
    timeout=45,
    extra_generation_config=None,
    enable_google_search=False,
    thinking_level=None,
):
    """Send a Gemini generateContent request and parse text/thinking/images/grounding cleanly."""
    model_path = _gemini_model_path(model)
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"{model_path}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
    )
    is_gemma = model.lower().split("/")[-1].startswith("gemma")
    req_parts = list(parts)
    if is_gemma and system_prompt:
        req_parts = [{"text": f"{system_prompt.strip()}\n\n"}] + req_parts

    gen_cfg = {}
    if temperature is not None:
        gen_cfg["temperature"] = temperature
    if max_tokens is not None and "nano-banana" not in model.lower():
        gen_cfg["maxOutputTokens"] = max_tokens
    norm_think = _normalize_gemini_thinking_level(model, thinking_level)
    if norm_think:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": norm_think}
    if extra_generation_config:
        gen_cfg.update(extra_generation_config)

    payload = {
        "contents": [{"role": "user", "parts": req_parts}],
        "generationConfig": gen_cfg,
    }
    if not is_gemma and system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
    if enable_google_search and not is_gemma:
        payload["tools"] = [{"google_search": {}}]

    start = time.monotonic()
    try:
        data = _http_json(url, method="POST", payload=payload, timeout=timeout)
    except ProviderError as exc:
        err_low = str(exc).lower()
        retried = False
        if "max_output_tokens is not supported" in err_low and "maxOutputTokens" in gen_cfg:
            gen_cfg.pop("maxOutputTokens", None)
            retried = True
        if "temperature is not supported" in err_low and "temperature" in gen_cfg:
            gen_cfg.pop("temperature", None)
            retried = True
        if (
            "thinkingConfig" in gen_cfg
            and (
                "thinkingconfig" in err_low
                or "thinkinglevel" in err_low
                or "thinking_level" in err_low
            )
        ):
            gen_cfg.pop("thinkingConfig", None)
            retried = True
        if (
            "tools" in payload
            and (
                "google_search" in err_low
                or "google search" in err_low
                or "search grounding" in err_low
                or "tools" in err_low
            )
        ):
            payload.pop("tools", None)
            retried = True
        if not retried:
            raise
        data = _http_json(url, method="POST", payload=payload, timeout=timeout)
    latency_ms = int((time.monotonic() - start) * 1000)

    candidates = data.get("candidates") or []
    if not candidates:
        block_reason = (data.get("promptFeedback") or {}).get("blockReason")
        raise ProviderError(
            f"Gemini returned no candidates (blockReason={block_reason})"
        )

    out_parts = ((candidates[0].get("content") or {}).get("parts")) or []
    thought_chunks = []
    text_chunks = []
    out_images = []
    for part in out_parts:
        if not isinstance(part, dict):
            continue
        inline = part.get("inlineData") or part.get("inline_data")
        if isinstance(inline, dict) and inline.get("data"):
            out_images.append(
                {
                    "mime_type": inline.get("mimeType") or inline.get("mime_type") or "image/png",
                    "data": inline.get("data"),
                }
            )
            continue
        txt = part.get("text") or ""
        if not txt:
            continue
        if part.get("thought") is True:
            thought_chunks.append(txt)
        else:
            text_chunks.append(txt)

    grounding_meta = candidates[0].get("groundingMetadata") or {}
    grounding_sources = []
    seen_urls = set()
    if isinstance(grounding_meta, dict):
        for chunk in grounding_meta.get("groundingChunks") or []:
            if not isinstance(chunk, dict):
                continue
            web = chunk.get("web") or {}
            if not isinstance(web, dict):
                continue
            uri = str(web.get("uri") or "").strip()
            if not uri or uri in seen_urls:
                continue
            seen_urls.add(uri)
            title = str(web.get("title") or uri).strip()
            grounding_sources.append({"title": title, "url": uri})
        raw_queries = grounding_meta.get("webSearchQueries") or []
        search_queries = [str(q).strip() for q in raw_queries if str(q).strip()]
    else:
        search_queries = []

    clean_text, inline_thought = strip_thinking("\n".join(text_chunks))
    if inline_thought:
        thought_chunks.append(inline_thought)

    return {
        "text": clean_text,
        "thinking": "\n\n".join(thought_chunks).strip(),
        "images": out_images,
        "grounding_sources": grounding_sources,
        "search_queries": search_queries,
        "usage": data.get("usageMetadata") or {},
        "finish_reason": candidates[0].get("finishReason") or "",
        "latency_ms": latency_ms,
        "model": model,
        "provider": "gemini",
    }




def chat_complete(
    provider,
    api_key,
    model,
    system_prompt,
    user_prompt,
    temperature=0.2,
    max_tokens=1024,
    timeout=45,
    enable_google_search=False,
    base_url=None,
    thinking_level=None,
):
    """Run a chat completion against Gemini, OpenRouter, Groq, Anthropic, DeepSeek, or OpenAI-compatible endpoints."""
    if not api_key and provider != "openai_compat":
        raise ProviderError(f"Missing API key for provider '{provider}'")
    if not model:
        raise ProviderError("Model ID cannot be empty")

    if provider == "gemini":
        return _gemini_generate_content(
            api_key=api_key,
            model=model,
            system_prompt=system_prompt,
            parts=[{"text": user_prompt}],
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            enable_google_search=enable_google_search,
            thinking_level=thinking_level,
        )

    start = time.monotonic()

    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": model,
            "max_tokens": max_tokens or 1024,
            "temperature": temperature,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        if system_prompt:
            payload["system"] = system_prompt
        data = _http_json(url, method="POST", payload=payload, headers=headers, timeout=timeout)
        latency_ms = int((time.monotonic() - start) * 1000)
        text_chunks = []
        thought_chunks = []
        for blk in data.get("content") or []:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type")
            if btype == "text":
                text_chunks.append(str(blk.get("text") or ""))
            elif btype == "thinking":
                t_val = str(blk.get("thinking") or "").strip()
                if t_val:
                    thought_chunks.append(t_val)
        clean_text, inline_thought = strip_thinking("\n".join(text_chunks))
        if inline_thought:
            thought_chunks.append(inline_thought)
        return {
            "text": clean_text,
            "thinking": "\n\n".join(thought_chunks).strip(),
            "usage": data.get("usage") or {},
            "latency_ms": latency_ms,
            "model": model,
            "provider": "anthropic",
        }

    if provider in ("openrouter", "groq", "deepseek", "openai_compat"):
        headers = {}
        if provider == "openrouter":
            url = "https://openrouter.ai/api/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "HTTP-Referer": "https://github.com/NascretisVibe/ai_desktop_companion",
                "X-Title": "Figures AI Desktop Companion",
            }
        elif provider == "groq":
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {"Authorization": f"Bearer {api_key}"}
        elif provider == "deepseek":
            url = "https://api.deepseek.com/v1/chat/completions"
            headers = {"Authorization": f"Bearer {api_key}"}
        else:
            root_url = (base_url or "http://127.0.0.1:11434/v1").rstrip("/")
            url = f"{root_url}/chat/completions"
            if api_key and api_key.lower() != "local":
                headers["Authorization"] = f"Bearer {api_key}"

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if provider == "deepseek":
            payload.update(normalize_deepseek_thinking_payload(thinking_level))
        data = _http_json(
            url, method="POST", payload=payload, headers=headers, timeout=timeout
        )
        latency_ms = int((time.monotonic() - start) * 1000)

        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(f"{provider} returned no choices")
        msg = choices[0].get("message") or {}
        raw_content = msg.get("content") or ""
        if isinstance(raw_content, list):
            raw_content = "\n".join(
                p.get("text", "") for p in raw_content if isinstance(p, dict)
            )
        clean_text, inline_thought = strip_thinking(raw_content)
        reasoning = (
            msg.get("reasoning") or msg.get("reasoning_content") or ""
        ).strip()
        if inline_thought:
            reasoning = f"{reasoning}\n\n{inline_thought}".strip()

        return {
            "text": clean_text,
            "thinking": reasoning,
            "usage": data.get("usage") or {},
            "latency_ms": latency_ms,
            "model": model,
            "provider": provider,
        }

    raise ProviderError(f"Unsupported chat provider: {provider}")


def chat_complete_multimodal(
    provider,
    api_key,
    model,
    system_prompt,
    user_prompt,
    images,
    temperature=0.1,
    max_tokens=4096,
    timeout=60,
    extra_generation_config=None,
    thinking_level=None,
):
    """Run a multimodal completion (text + inline PNG/JPEG images) on Gemini or DeepSeek Flash."""
    if provider == "deepseek":
        if not api_key:
            raise ProviderError("Missing API key for provider 'deepseek'")
        if not model:
            raise ProviderError("Model ID cannot be empty")
        if "v4-pro" in model.lower():
            raise ProviderError(
                "deepseek-v4-pro does not support vision; use deepseek-flash or gemini-helium."
            )
        content_blocks = []
        for img in images or []:
            mime_type = img.get("mime_type") or "image/png"
            b64_data = img.get("data") or ""
            if b64_data:
                content_blocks.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{b64_data}"},
                    }
                )
        content_blocks.append({"type": "text", "text": user_prompt})
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": content_blocks})
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        payload.update(normalize_deepseek_thinking_payload(thinking_level))
        start = time.monotonic()
        data = _http_json(
            "https://api.deepseek.com/v1/chat/completions",
            method="POST",
            payload=payload,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
        latency_ms = int((time.monotonic() - start) * 1000)
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("deepseek returned no choices")
        msg = choices[0].get("message") or {}
        raw_content = msg.get("content") or ""
        if isinstance(raw_content, list):
            raw_content = "\n".join(
                p.get("text", "") for p in raw_content if isinstance(p, dict)
            )
        clean_text, inline_thought = strip_thinking(raw_content)
        reasoning = (
            msg.get("reasoning") or msg.get("reasoning_content") or ""
        ).strip()
        if inline_thought:
            reasoning = f"{reasoning}\n\n{inline_thought}".strip()
        return {
            "text": clean_text,
            "thinking": reasoning,
            "usage": data.get("usage") or {},
            "latency_ms": latency_ms,
            "model": model,
            "provider": "deepseek",
        }

    if provider != "gemini":
        raise ProviderError(
            f"Multimodal image segmentation currently supports 'gemini' and 'deepseek' (got '{provider}')"
        )
    if not api_key:
        raise ProviderError("Missing API key for provider 'gemini'")
    if not model:
        raise ProviderError("Model ID cannot be empty")

    parts = []
    for img in images or []:
        mime_type = img.get("mime_type") or "image/png"
        b64_data = img.get("data") or ""
        if b64_data:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": mime_type,
                        "data": b64_data,
                    }
                }
            )
    parts.append({"text": user_prompt})

    return _gemini_generate_content(
        api_key=api_key,
        model=model,
        system_prompt=system_prompt,
        parts=parts,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
        extra_generation_config=extra_generation_config,
        thinking_level=thinking_level,
    )


def embed_texts(
    api_key,
    model,
    texts,
    task_type="RETRIEVAL_DOCUMENT",
    batch_size=50,
    timeout=60,
):
    """Generate Gemini embeddings in batches via :batchEmbedContents."""
    if not api_key:
        raise ProviderError("Missing Gemini API key for embeddings")
    if not texts:
        return []
    model_path = _gemini_model_path(model or "gemini-embedding-2")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"{model_path}:batchEmbedContents?key={urllib.parse.quote(api_key, safe='')}"
    )

    vectors = []
    for i in range(0, len(texts), batch_size):
        chunk = texts[i : i + batch_size]
        requests = [
            {
                "model": model_path,
                "content": {"parts": [{"text": text}]},
                "taskType": task_type,
            }
            for text in chunk
        ]
        data = _http_json(
            url, method="POST", payload={"requests": requests}, timeout=timeout
        )
        embs = data.get("embeddings") or []
        if len(embs) != len(chunk):
            raise ProviderError(
                f"Expected {len(chunk)} embeddings, got {len(embs)}"
            )
        for item in embs:
            vectors.append(item.get("values") or [])
    return vectors


def embed_query(api_key, model, query, timeout=30):
    """Generate a single Gemini query embedding via :embedContent."""
    if not api_key:
        raise ProviderError("Missing Gemini API key for embeddings")
    model_path = _gemini_model_path(model or "gemini-embedding-2")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"{model_path}:embedContent?key={urllib.parse.quote(api_key, safe='')}"
    )
    payload = {
        "model": model_path,
        "content": {"parts": [{"text": query}]},
        "taskType": "RETRIEVAL_QUERY",
    }
    data = _http_json(url, method="POST", payload=payload, timeout=timeout)
    values = (data.get("embedding") or {}).get("values")
    if not values:
        raise ProviderError("Embedding response contained no vector values")
    return values


def infer_provider_for_model(model, fallback=None, cfg=None):
    """Auto-infer provider ID from a model name (with optional config presets & fallback)."""
    raw = str(model or "").strip()
    fb = str(fallback or "gemini").strip().lower() or "gemini"
    if not raw:
        return fb
    low = raw.lower()

    presets = (cfg or {}).get("model_presets") if isinstance(cfg, dict) else None
    if isinstance(presets, dict):
        fb_list = presets.get(fb)
        if isinstance(fb_list, list) and any(str(x).strip().lower() == low for x in fb_list):
            return fb
        for pv, models in presets.items():
            if isinstance(models, list) and any(str(x).strip().lower() == low for x in models):
                return str(pv).strip().lower()

    if low.startswith("deepseek"):
        return "deepseek"
    if low.startswith(("gemini", "gemma", "models/gemini", "models/gemma")):
        return "gemini"
    if low.startswith("claude"):
        return "anthropic"
    if ":free" in low or low.startswith(
        ("google/", "anthropic/", "openai/", "meta-llama/", "mistralai/", "deepseek/", "openrouter/")
    ):
        return "openrouter"
    if low.startswith(("llama-3.", "llama3-", "mixtral-", "qwen/qwen3")):
        return "groq"
    return fb


def list_models(provider, api_key, timeout=20, base_url=None):
    """Fetch live model IDs from Gemini, OpenRouter, Groq, DeepSeek, Anthropic, or OpenAI-compat."""
    if not api_key and provider != "openai_compat":
        raise ProviderError(f"Missing API key for provider '{provider}'")

    if provider == "gemini":
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models"
            f"?pageSize=200&key={urllib.parse.quote(api_key, safe='')}"
        )
        data = _http_json(url, method="GET", timeout=timeout)
        models = []
        for entry in data.get("models") or []:
            name = (entry.get("name") or "").replace("models/", "")
            methods = entry.get("supportedGenerationMethods") or []
            if name and (
                "generateContent" in methods or "embedContent" in methods
            ):
                models.append(name)
        return sorted(set(models))

    if provider == "openrouter":
        url = "https://openrouter.ai/api/v1/models"
        data = _http_json(
            url,
            method="GET",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
        return sorted(
            {m.get("id") for m in (data.get("data") or []) if m.get("id")}
        )

    if provider == "groq":
        url = "https://api.groq.com/openai/v1/models"
        data = _http_json(
            url,
            method="GET",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
        return sorted(
            {m.get("id") for m in (data.get("data") or []) if m.get("id")}
        )

    if provider == "deepseek":
        url = "https://api.deepseek.com/v1/models"
        data = _http_json(
            url,
            method="GET",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
        return sorted(
            {m.get("id") for m in (data.get("data") or []) if m.get("id")}
        )

    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/models"
        data = _http_json(
            url,
            method="GET",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            timeout=timeout,
        )
        return sorted(
            {m.get("id") for m in (data.get("data") or []) if m.get("id")}
        )

    if provider == "openai_compat":
        root = (base_url or "http://127.0.0.1:11434/v1").strip().rstrip("/")
        url = f"{root}/models"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
        data = _http_json(url, method="GET", headers=headers, timeout=timeout)
        return sorted(
            {m.get("id") for m in (data.get("data") or []) if m.get("id")}
        )

    raise ProviderError(f"Unsupported provider: {provider}")


def gemini_decide(
    api_key,
    input_data,
    questions,
    model="gemini-decision-2",
    timeout=15,
):
    """Evaluate typed discriminative questions via Gemini Decisions API (zero output tokens)."""
    if not api_key:
        raise ProviderError("Missing API key for provider 'gemini'")
    chosen_model = (model or "gemini-decision-2").strip()
    url = (
        "https://generativelanguage.googleapis.com/v1beta/decisions"
        f"?key={urllib.parse.quote(api_key, safe='')}"
    )
    payload = {
        "model": chosen_model,
        "input": input_data,
        "questions": questions,
    }
    start = time.monotonic()
    data = _http_json(url, method="POST", payload=payload, timeout=timeout)
    latency_ms = int((time.monotonic() - start) * 1000)
    return {
        "answers": data.get("answers") or {},
        "usage": data.get("usageMetadata") or {},
        "latency_ms": latency_ms,
        "model": chosen_model,
        "provider": "gemini",
    }


def _wrap_pcm16_as_wav(pcm_bytes, sample_rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def synthesize_gemini_tts(
    api_key,
    text,
    voice_name="Kore",
    model="gemini-3.8-flash-lite-tts",
    timeout=25,
):
    """Synthesize speech audio bytes via Gemini TTS generateContent endpoint.

    Returns ``(wav_bytes, mime_type)``. Headerless PCM (``audio/l16``/``audio/pcm``)
    is automatically wrapped in a 24 kHz 16-bit mono RIFF WAV container.
    """
    if not api_key:
        raise ProviderError("Missing Gemini API key for TTS")
    clean_text = (text or "").strip()
    if not clean_text:
        raise ProviderError("Cannot synthesize empty TTS text")

    chosen_model = (model or "gemini-3.8-flash-lite-tts").strip()
    chosen_voice = (voice_name or "Kore").strip()
    model_path = _gemini_model_path(chosen_model)
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"{model_path}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": clean_text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": chosen_voice}
                }
            },
        },
    }
    data = _http_json(url, method="POST", payload=payload, timeout=timeout)
    candidates = data.get("candidates") or []
    parts = (
        (candidates[0].get("content") or {}).get("parts") or []
        if candidates
        else []
    )
    for part in parts:
        inline = part.get("inlineData") or part.get("inline_data")
        if isinstance(inline, dict) and inline.get("data"):
            mime = str(inline.get("mimeType") or inline.get("mime_type") or "audio/wav")
            raw = base64.b64decode(inline["data"])
            low_mime = mime.lower()
            if ("l16" in low_mime or "pcm" in low_mime) and not raw.startswith(b"RIFF"):
                sr = 24000
                rate_match = re.search(r"rate=(\d+)", low_mime)
                if rate_match:
                    sr = max(8000, int(rate_match.group(1)))
                raw = _wrap_pcm16_as_wav(raw, sample_rate=sr)
                mime = "audio/wav"
            return raw, mime
    raise ProviderError("Gemini TTS response contained no inline audio data")


def _summarize_tool_calls(tool_calls_log):
    """Build a compact human-readable summary of executed agent tool calls."""
    if not tool_calls_log:
        return "0 calls"
    reads = sum(1 for tc in tool_calls_log if tc.get("name") in ("read_file", "search_code", "list_files", "search_threads"))
    edits = sum(1 for tc in tool_calls_log if tc.get("name") in ("edit_file", "write_file", "manage_threads"))
    cmds = sum(1 for tc in tool_calls_log if tc.get("name") in ("run_shell", "git_checkpoint"))
    parts = [f"{len(tool_calls_log)} total"]
    if reads:
        parts.append(f"{reads} read/search")
    if edits:
        parts.append(f"{edits} edit/manage")
    if cmds:
        parts.append(f"{cmds} shell/git")
    return ", ".join(parts)


def gemini_agent_turn(
    api_key,
    model,
    system_prompt,
    user_prompt,
    tool_declarations,
    tool_executor,
    temperature=0.25,
    max_tokens=16384,
    timeout=60,
    max_steps=10,
    on_tool_event=None,
    thinking_level=None,
    auto_continue_segments=0,
    media_items=None,
    cancel_event=None,
):
    """Run a multi-step Gemini native function-calling loop (preserving thoughtSignature parts)."""
    if not api_key:
        raise ProviderError("Missing API key for provider 'gemini'")
    if not model:
        raise ProviderError("Model ID cannot be empty")
    model_path = _gemini_model_path(model)
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"{model_path}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
    )
    is_gemma = model.lower().split("/")[-1].startswith("gemma")
    first_text = f"{system_prompt.strip()}\n\n{user_prompt}" if (is_gemma and system_prompt) else user_prompt
    first_parts = []
    for item in media_items or []:
        if not isinstance(item, dict):
            continue
        b64_data = item.get("data") or ""
        if b64_data:
            first_parts.append(
                {
                    "inlineData": {
                        "mimeType": item.get("mime_type") or "image/png",
                        "data": b64_data,
                    }
                }
            )
    first_parts.append({"text": first_text})
    contents = [{"role": "user", "parts": first_parts}]
    tool_calls_log = []
    thought_chunks = []
    usage_totals = {
        "promptTokenCount": 0,
        "cachedContentTokenCount": 0,
        "candidatesTokenCount": 0,
        "thoughtsTokenCount": 0,
        "totalTokenCount": 0,
    }
    start = time.monotonic()

    def _accum_usage(resp_data):
        meta = (resp_data or {}).get("usageMetadata") if isinstance(resp_data, dict) else None
        if not isinstance(meta, dict):
            return
        for key in usage_totals:
            val = meta.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                usage_totals[key] += val

    def _post(allow_tools=True, override_thinking=None):
        gen_cfg = {"temperature": temperature}
        if max_tokens is not None and "nano-banana" not in model.lower():
            gen_cfg["maxOutputTokens"] = max_tokens
        eff_think = thinking_level if override_thinking is None else override_thinking
        norm_think = _normalize_gemini_thinking_level(model, eff_think)
        if norm_think:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": norm_think}
        payload = {"contents": contents, "generationConfig": gen_cfg}
        if not is_gemma and system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if allow_tools and tool_declarations:
            payload["tools"] = [{"functionDeclarations": tool_declarations}]
        try:
            return _http_json(url, method="POST", payload=payload, timeout=timeout)
        except ProviderError as exc:
            err_low = str(exc).lower()
            if "thinkingConfig" in gen_cfg and (
                "thinkingconfig" in err_low
                or "thinkinglevel" in err_low
                or "thinking_level" in err_low
            ):
                gen_cfg.pop("thinkingConfig", None)
                return _http_json(url, method="POST", payload=payload, timeout=timeout)
            raise

    segments = 1 + max(0, min(3, int(auto_continue_segments or 0)))
    steps_per_seg = max(1, int(max_steps))
    hit_step_limit = True

    for seg in range(segments):
        if seg > 0:
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Continue directly from your current progress—do NOT re-list or re-read files "
                                "already in this conversation. Apply your edits, run verification tests, and "
                                "give your final concise JSON reply."
                            )
                        }
                    ],
                }
            )
        seg_finished = False
        for _step in range(steps_per_seg):
            if cancel_event is not None and cancel_event.is_set():
                return {
                    "text": "(Turn cancelled by user.)",
                    "thinking": "\n\n".join(thought_chunks).strip(),
                    "tool_calls": tool_calls_log,
                    "tool_summary": _summarize_tool_calls(tool_calls_log),
                    "hit_step_limit": False,
                    "cancelled": True,
                    "usage": {k: v for k, v in usage_totals.items() if v},
                    "latency_ms": int((time.monotonic() - start) * 1000),
                    "model": model,
                    "provider": "gemini",
                }
            data = _post(allow_tools=True)
            if cancel_event is not None and cancel_event.is_set():
                return {
                    "text": "(Turn cancelled by user.)",
                    "thinking": "\n\n".join(thought_chunks).strip(),
                    "tool_calls": tool_calls_log,
                    "tool_summary": _summarize_tool_calls(tool_calls_log),
                    "hit_step_limit": False,
                    "cancelled": True,
                    "usage": {k: v for k, v in usage_totals.items() if v},
                    "latency_ms": int((time.monotonic() - start) * 1000),
                    "model": model,
                    "provider": "gemini",
                }
            _accum_usage(data)
            candidates = data.get("candidates") or []
            if not candidates:
                raise ProviderError("Gemini agent loop returned no candidates")
            model_content = candidates[0].get("content") or {}
            parts = list(model_content.get("parts") or [])
            contents.append({"role": "model", "parts": parts})

            fn_calls = []
            text_chunks = []
            for p in parts:
                if not isinstance(p, dict):
                    continue
                if p.get("thought") and p.get("text"):
                    thought_chunks.append(str(p["text"]).strip())
                elif p.get("functionCall"):
                    fn_calls.append(p["functionCall"])
                elif p.get("text"):
                    text_chunks.append(str(p["text"]))

            if not fn_calls:
                clean_text, inline_thought = strip_thinking("\n".join(text_chunks))
                if inline_thought:
                    thought_chunks.append(inline_thought)
                tool_summary = _summarize_tool_calls(tool_calls_log)
                hit_step_limit = False
                seg_finished = True
                return {
                    "text": clean_text,
                    "thinking": "\n\n".join(thought_chunks).strip(),
                    "tool_calls": tool_calls_log,
                    "tool_summary": tool_summary,
                    "hit_step_limit": False,
                    "usage": {k: v for k, v in usage_totals.items() if v},
                    "latency_ms": int((time.monotonic() - start) * 1000),
                    "model": model,
                    "provider": "gemini",
                }

            resp_parts = []
            extra_image_parts = []
            for fc in fn_calls:
                if cancel_event is not None and cancel_event.is_set():
                    return {
                        "text": "(Turn cancelled by user.)",
                        "thinking": "\n\n".join(thought_chunks).strip(),
                        "tool_calls": tool_calls_log,
                        "tool_summary": _summarize_tool_calls(tool_calls_log),
                        "hit_step_limit": False,
                        "cancelled": True,
                        "usage": {k: v for k, v in usage_totals.items() if v},
                        "latency_ms": int((time.monotonic() - start) * 1000),
                        "model": model,
                        "provider": "gemini",
                    }
                fn_name = str(fc.get("name") or "")
                fn_args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                res = tool_executor(fn_name, fn_args)
                if not isinstance(res, dict):
                    res = {"ok": True, "result": res}
                clean_res = dict(res)
                attach_b64 = clean_res.pop("_attach_image_b64", None)
                attach_mime = clean_res.pop("_attach_image_mime", "image/jpeg") or "image/jpeg"
                if attach_b64:
                    extra_image_parts.append(
                        {"inlineData": {"mimeType": str(attach_mime), "data": str(attach_b64)}}
                    )
                ev = {
                    "name": fn_name,
                    "args": fn_args,
                    "ok": bool(clean_res.get("ok", False)),
                    "step": len(tool_calls_log) + 1,
                }
                if fn_name == "call_companion":
                    ev["result"] = clean_res
                elif fn_name == "grounded_web_search":
                    ev["result"] = {
                        "backend": clean_res.get("backend"),
                        "sources": list(clean_res.get("sources") or ())[:6],
                    }
                tool_calls_log.append(ev)
                if callable(on_tool_event):
                    try:
                        on_tool_event(ev)
                    except Exception:
                        pass
                resp_parts.append(
                    {
                        "functionResponse": {
                            "name": fn_name,
                            "response": {"result": clean_res},
                        }
                    }
                )
            if extra_image_parts:
                resp_parts.extend(extra_image_parts)
            contents.append({"role": "user", "parts": resp_parts})
        if seg_finished:
            break

    # Step limit reached — use low thinking so CoT never starves the wrap-up text.
    contents.append(
        {
            "role": "user",
            "parts": [
                {
                    "text": (
                        "Stop calling tools now and output your concise final JSON response summarizing "
                        "what you inspected, changed, and verified, plus what remains."
                    )
                }
            ],
        }
    )
    data = _post(allow_tools=False, override_thinking="low")
    _accum_usage(data)
    candidates = data.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    text_chunks = [str(p.get("text")) for p in parts if isinstance(p, dict) and p.get("text") and not p.get("thought")]
    clean_text, inline_thought = strip_thinking("\n".join(text_chunks))
    if inline_thought:
        thought_chunks.append(inline_thought)
    tool_summary = _summarize_tool_calls(tool_calls_log)
    if not clean_text.strip():
        clean_text = (
            f"Reached the tool step limit after {len(tool_calls_log)} tool calls ({tool_summary}). "
            "Send 'continue' to keep going or raise Max Tool Steps in Settings."
        )
    return {
        "text": clean_text,
        "thinking": "\n\n".join(thought_chunks).strip(),
        "tool_calls": tool_calls_log,
        "tool_summary": tool_summary,
        "hit_step_limit": hit_step_limit,
        "usage": {k: v for k, v in usage_totals.items() if v},
        "latency_ms": int((time.monotonic() - start) * 1000),
        "model": model,
        "provider": "gemini",
    }


def _lowercase_json_schema(node):
    """Recursively convert Gemini uppercase JSON schema types to standard OpenAI lowercase types."""
    if isinstance(node, list):
        return [_lowercase_json_schema(x) for x in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for k, v in node.items():
        if k == "type" and isinstance(v, str):
            out[k] = v.lower()
        else:
            out[k] = _lowercase_json_schema(v)
    return out


def _gemini_decls_to_openai_tools(tool_declarations):
    """Convert Gemini functionDeclarations list into OpenAI/DeepSeek ``tools`` schema."""
    tools = []
    for decl in tool_declarations or ():
        if not isinstance(decl, dict) or not decl.get("name"):
            continue
        params = _lowercase_json_schema(decl.get("parameters") or {"type": "object", "properties": {}})
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": str(decl["name"]),
                    "description": str(decl.get("description") or ""),
                    "parameters": params,
                },
            }
        )
    return tools


def openai_compatible_agent_turn(
    provider,
    api_key,
    model,
    system_prompt,
    user_prompt,
    tool_declarations,
    tool_executor,
    temperature=0.25,
    max_tokens=8192,
    timeout=90,
    max_steps=10,
    on_tool_event=None,
    thinking_level=None,
    auto_continue_segments=0,
    media_items=None,
    cancel_event=None,
    base_url="https://api.deepseek.com/v1",
):
    """Run a multi-step OpenAI/DeepSeek native function-calling loop with optional vision & mid-turn screenshots."""
    if provider == "deepseek":
        if not api_key:
            raise ProviderError("Missing API key for provider 'deepseek'")
        endpoint_url = "https://api.deepseek.com/v1/chat/completions"
    else:
        endpoint_url = f"{str(base_url or '').rstrip('/')}/chat/completions"
    if not model:
        raise ProviderError("Model ID cannot be empty")

    vision_ok = "v4-pro" not in str(model).lower()
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})

    if media_items and vision_ok:
        first_blocks = []
        for item in media_items:
            if not isinstance(item, dict):
                continue
            b64_data = item.get("data") or ""
            mime_t = item.get("mime_type") or "image/png"
            if b64_data and str(mime_t).lower().startswith("image/"):
                first_blocks.append(
                    {"type": "image_url", "image_url": {"url": f"data:{mime_t};base64,{b64_data}"}}
                )
        first_blocks.append({"type": "text", "text": user_prompt})
        messages.append({"role": "user", "content": first_blocks})
    else:
        messages.append({"role": "user", "content": user_prompt})

    openai_tools = _gemini_decls_to_openai_tools(tool_declarations)
    tool_calls_log = []
    thought_chunks = []
    usage_totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    start = time.monotonic()

    def _accum_usage(resp_data):
        meta = (resp_data or {}).get("usage") if isinstance(resp_data, dict) else None
        if not isinstance(meta, dict):
            return
        for key in usage_totals:
            val = meta.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                usage_totals[key] += val

    def _post(allow_tools=True, override_thinking=None):
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if allow_tools and openai_tools:
            payload["tools"] = openai_tools
            payload["tool_choice"] = "auto"
        if provider == "deepseek":
            eff_think = thinking_level if override_thinking is None else override_thinking
            payload.update(normalize_deepseek_thinking_payload(eff_think))
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        return _http_json(endpoint_url, method="POST", payload=payload, headers=headers, timeout=timeout)

    def _cancelled_res():
        return {
            "text": "(Turn cancelled by user.)",
            "thinking": "\n\n".join(thought_chunks).strip(),
            "tool_calls": tool_calls_log,
            "tool_summary": _summarize_tool_calls(tool_calls_log),
            "hit_step_limit": False,
            "cancelled": True,
            "usage": {k: v for k, v in usage_totals.items() if v},
            "latency_ms": int((time.monotonic() - start) * 1000),
            "model": model,
            "provider": provider,
        }

    segments = 1 + max(0, min(3, int(auto_continue_segments or 0)))
    steps_per_seg = max(1, int(max_steps))
    hit_step_limit = True

    for seg in range(segments):
        if seg > 0:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Continue directly from your current progress—do NOT re-read files already in this conversation. "
                        "Finish your tool calls and give your final concise JSON reply."
                    ),
                }
            )
        seg_finished = False
        for _step in range(steps_per_seg):
            if cancel_event is not None and cancel_event.is_set():
                return _cancelled_res()
            data = _post(allow_tools=True)
            if cancel_event is not None and cancel_event.is_set():
                return _cancelled_res()
            _accum_usage(data)
            choices = data.get("choices") or []
            if not choices:
                raise ProviderError(f"{provider} agent loop returned no choices")
            msg = choices[0].get("message") or {}
            raw_content = msg.get("content") or ""
            if isinstance(raw_content, list):
                raw_content = "\n".join(p.get("text", "") for p in raw_content if isinstance(p, dict))
            reasoning = (msg.get("reasoning") or msg.get("reasoning_content") or "").strip()
            if reasoning:
                thought_chunks.append(reasoning)
            fn_calls = list(msg.get("tool_calls") or [])

            if not fn_calls:
                clean_text, inline_thought = strip_thinking(raw_content)
                if inline_thought:
                    thought_chunks.append(inline_thought)
                hit_step_limit = False
                seg_finished = True
                return {
                    "text": clean_text,
                    "thinking": "\n\n".join(thought_chunks).strip(),
                    "tool_calls": tool_calls_log,
                    "tool_summary": _summarize_tool_calls(tool_calls_log),
                    "hit_step_limit": False,
                    "usage": {k: v for k, v in usage_totals.items() if v},
                    "latency_ms": int((time.monotonic() - start) * 1000),
                    "model": model,
                    "provider": provider,
                }

            assistant_msg = {"role": "assistant", "content": raw_content or "", "tool_calls": fn_calls}
            if msg.get("reasoning_content"):
                assistant_msg["reasoning_content"] = msg["reasoning_content"]
            messages.append(assistant_msg)

            extra_image_blocks = []
            for tc in fn_calls:
                if cancel_event is not None and cancel_event.is_set():
                    return _cancelled_res()
                tc_id = str(tc.get("id") or f"call_{len(tool_calls_log) + 1}")
                fn_obj = tc.get("function") or {}
                fn_name = str(fn_obj.get("name") or "")
                raw_args = fn_obj.get("arguments")
                if isinstance(raw_args, dict):
                    fn_args = raw_args
                elif isinstance(raw_args, str) and raw_args.strip():
                    try:
                        parsed_a = json.loads(raw_args)
                        fn_args = parsed_a if isinstance(parsed_a, dict) else {}
                    except json.JSONDecodeError:
                        fn_args = {}
                else:
                    fn_args = {}

                res = tool_executor(fn_name, fn_args)
                if not isinstance(res, dict):
                    res = {"ok": True, "result": res}
                clean_res = dict(res)
                attach_b64 = clean_res.pop("_attach_image_b64", None)
                attach_mime = clean_res.pop("_attach_image_mime", "image/jpeg") or "image/jpeg"
                if attach_b64 and vision_ok:
                    extra_image_blocks.append(
                        {"type": "image_url", "image_url": {"url": f"data:{attach_mime};base64,{attach_b64}"}}
                    )
                ev = {
                    "name": fn_name,
                    "args": fn_args,
                    "ok": bool(clean_res.get("ok", False)),
                    "step": len(tool_calls_log) + 1,
                }
                if fn_name == "call_companion":
                    ev["result"] = clean_res
                elif fn_name == "grounded_web_search":
                    ev["result"] = {
                        "backend": clean_res.get("backend"),
                        "sources": list(clean_res.get("sources") or ())[:6],
                    }
                tool_calls_log.append(ev)
                if callable(on_tool_event):
                    try:
                        on_tool_event(ev)
                    except Exception:
                        pass
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "content": json.dumps(clean_res, ensure_ascii=False),
                    }
                )
            if extra_image_blocks:
                extra_image_blocks.append(
                    {"type": "text", "text": "Here is the live screenshot returned by the browser tool above."}
                )
                messages.append({"role": "user", "content": extra_image_blocks})
        if seg_finished:
            break

    messages.append(
        {
            "role": "user",
            "content": (
                "Stop calling tools now and output your concise final JSON response summarizing "
                "what you inspected, changed, and verified, plus what remains."
            ),
        }
    )
    data = _post(allow_tools=False, override_thinking="low")
    _accum_usage(data)
    choices = data.get("choices") or []
    msg = (choices[0].get("message") or {}) if choices else {}
    raw_content = msg.get("content") or ""
    clean_text, inline_thought = strip_thinking(raw_content)
    if inline_thought:
        thought_chunks.append(inline_thought)
    tool_summary = _summarize_tool_calls(tool_calls_log)
    if not clean_text.strip():
        clean_text = (
            f"Reached the tool step limit after {len(tool_calls_log)} tool calls ({tool_summary}). "
            "Send 'continue' to keep going or raise Max Tool Steps in Settings."
        )
    return {
        "text": clean_text,
        "thinking": "\n\n".join(thought_chunks).strip(),
        "tool_calls": tool_calls_log,
        "tool_summary": tool_summary,
        "hit_step_limit": hit_step_limit,
        "usage": {k: v for k, v in usage_totals.items() if v},
        "latency_ms": int((time.monotonic() - start) * 1000),
        "model": model,
        "provider": provider,
    }
