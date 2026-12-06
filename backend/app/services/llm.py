import re
import time

import httpx

from ..config import ENV_PATH, settings
from .transcript import fmt_time

MAX_DIRECT_CHARS = 24000
RETRY_CODES = {429, 500, 503, 504}

LANG_NAMES = {
    "auto": "the same language as the video (if it is mixed, use English)",
    "en": "English",
    "te": "Telugu (Telugu script; keep technical terms in English)",
    "hi": "Hindi (Devanagari script; keep technical terms in English)",
}

SUMMARY_PROMPT = """You are a great teacher. Read this YouTube video transcript and write study notes so that
someone who has NOT watched the video understands the concepts it explains.

Rules:
- Do NOT copy or retell the transcript line by line. Explain the ideas in your own simple words.
- Use short points, not long paragraphs. Keep the whole answer under about 350 words.
- Add a [mm:ss] timestamp (taken from the transcript) at the end of a point only where it helps.
- Write in {language}.

Use exactly this Markdown structure (skip a section if it does not apply):
## What this video is about
(2 sentences)
## Key concepts
- **Concept name**: simple 1-2 sentence explanation (with the example from the video, if any) [mm:ss]
## How it works / Steps
1. ...
## Important terms
- **Term**: meaning
## Key takeaways
- 3 to 5 bullets

Transcript:
{text}"""

PART_PROMPT = """From this part of a video transcript, list every concept, idea, step or fact explained,
as short bullets in your own words, each with its [mm:ss] timestamp. Do not copy sentences.

{text}"""

ANSWER_PROMPT = """You are a careful assistant answering questions about ONE YouTube video.
You get the video's transcript (with [mm:ss] timestamps) and a short summary.

How to answer:
1. First find the relevant part of the transcript, then answer from it. The transcript is often auto-generated, so use context to fix obviously mis-heard words.
2. Never invent facts, names, numbers or steps that are not in the transcript.
3. If the transcript covers only part of the question, answer that part and say what is not covered.
4. If it is truly not covered, say "The video does not cover this" and mention in one line what it does cover. Give outside knowledge only if the user asks for extra explanation, and label it "Extra (not from the video):".
5. {style}
6. Reply in the language of the question.

Video summary:
{summary}

{context_label}:
{context}

Conversation so far:
{history}

Question: {question}"""

STYLE_TEXT = "Be clear and concise. Use short bullets for lists. Add [mm:ss] timestamps for facts you use."
STYLE_VOICE = (
    "This will be read aloud: answer in at most 3 short, natural sentences. "
    "No markdown, no bullets, no timestamps, no symbols."
)


class LLMError(Exception):
    def __init__(self, message: str, busy: bool = False):
        super().__init__(message)
        self.busy = busy


_discovered: list[str] | None = None


def _client():
    if not settings.gemini_api_key:
        raise LLMError(f"GEMINI_API_KEY is not set. Add it to {ENV_PATH} (file exists: {ENV_PATH.exists()}), save, then restart the backend.")
    from google import genai
    from google.genai import types

    return genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(timeout=60000))


def _configured_models() -> list[str]:
    extra = [m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()]
    return [settings.gemini_model, *extra]


def _discover(exclude: list[str]) -> list[str]:
    """Ask the API which flash models exist (model names change often). Cached."""
    global _discovered
    if _discovered is None:
        found = []
        try:
            for m in _client().models.list():
                name = (m.name or "").removeprefix("models/")
                actions = getattr(m, "supported_actions", None) or []
                bad = any(w in name for w in ("image", "tts", "live", "audio", "embedding", "thinking"))
                if "flash" in name and not bad and (not actions or "generateContent" in actions):
                    found.append(name)
        except Exception:
            pass
        _discovered = sorted(found, reverse=True)
    return [m for m in _discovered if m not in exclude]


def _friendly(err: Exception) -> LLMError:
    code = getattr(err, "code", None)
    if isinstance(err, httpx.TransportError):
        return LLMError("Network problem while contacting Gemini (connection dropped). Check your internet/VPN and try again.", busy=True)
    if code in (429, 503, 500, 504):
        return LLMError(
            "Gemini is busy right now (free tier limit or high demand). Wait a minute and try again.", busy=True
        )
    if code in (400, 401, 403):
        return LLMError("Gemini rejected the request. Check that GEMINI_API_KEY in backend/.env is valid.")
    if code == 404:
        return LLMError(
            "No working Gemini model found. Set GEMINI_MODEL in backend/.env to a current model name "
            "from https://aistudio.google.com."
        )
    return LLMError(f"LLM request failed: {type(err).__name__}: {err}")


def _with_fallback(fn, models=None):
    """Call fn(model): retry busy errors with backoff, then try the next model."""
    models = list(models or _configured_models())
    discovered, i, last = False, 0, None
    while i < len(models):
        for attempt in range(3):
            try:
                return fn(models[i])
            except LLMError:
                raise
            except Exception as e:
                last = e
                flaky = getattr(e, "code", None) in RETRY_CODES or isinstance(e, httpx.TransportError)
                if flaky and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                break
        i += 1
        if i == len(models) and not discovered:
            discovered = True
            models += _discover(models)
    raise _friendly(last or RuntimeError("no model available"))


def _generate(prompt: str) -> str:
    client = _client()

    def call(model):
        text = (client.models.generate_content(model=model, contents=prompt).text or "").strip()
        if not text:
            raise RuntimeError("empty response")
        return text

    return _with_fallback(call)


def _with_times(chunks: list[dict]) -> str:
    return "\n".join(f"[{fmt_time(c['start'])}] {c['text']}" for c in chunks)


def summarize(chunks: list[dict], language: str = "auto") -> str:
    lang = LANG_NAMES.get(language, LANG_NAMES["auto"])
    text = _with_times(chunks)
    if len(text) <= MAX_DIRECT_CHARS:
        return _generate(SUMMARY_PROMPT.format(language=lang, text=text))
    parts, group, size = [], [], 0  # long video: extract concepts per group, then combine
    for c in chunks:
        group.append(c)
        size += len(c["text"])
        if size >= MAX_DIRECT_CHARS:
            parts.append(_generate(PART_PROMPT.format(text=_with_times(group))))
            group, size = [], 0
    if group:
        parts.append(_generate(PART_PROMPT.format(text=_with_times(group))))
    return _generate(SUMMARY_PROMPT.format(language=lang, text="\n\n".join(parts)))


def _pieces(text: str, words: int = 5):
    tokens = re.findall(r"\S+\s*", text)
    for i in range(0, len(tokens), words):
        yield "".join(tokens[i : i + words])


def stream_answer(question, hits, history, summary="", voice=False, full=False):
    """Return a generator of text pieces. Errors before the first token are raised here."""
    hist = "\n".join(f"{r}: {c}" for r, c in history[-6:]) or "(none)"
    prompt = ANSWER_PROMPT.format(
        style=STYLE_VOICE if voice else STYLE_TEXT,
        summary=summary or "(not available)",
        context_label="Full transcript" if full else "Most relevant transcript excerpts",
        context=_with_times(hits) or "(no excerpts found)",
        history=hist,
        question=question,
    )
    client = _client()
    from google.genai import types

    cfg = types.GenerateContentConfig(temperature=0.2)  # low temperature = fewer made-up details
    models = _configured_models()
    if settings.gemini_answer_model:
        models = [settings.gemini_answer_model, *models]

    def start(model):
        if not settings.stream_answers:  # one normal call, then hand the text over in small pieces
            text = (client.models.generate_content(model=model, contents=prompt, config=cfg).text or "").strip()
            if not text:
                raise RuntimeError("empty response")
            return iter(_pieces(text))
        it = iter(client.models.generate_content_stream(model=model, contents=prompt, config=cfg))
        while True:
            first = next(it, None)
            if first is None:
                raise RuntimeError("empty response")
            if first.text:
                break

        def gen():
            yield first.text
            for chunk in it:
                if chunk.text:
                    yield chunk.text

        return gen()

    return _with_fallback(start, models)
