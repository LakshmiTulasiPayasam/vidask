import re
from urllib.parse import parse_qs, urlparse

ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


class TranscriptError(Exception):
    pass


def extract_video_id(url: str) -> str:
    """Return the 11-char YouTube video id from common URL formats, or raise ValueError."""
    url = url.strip()
    if ID_RE.match(url):
        return url
    parsed = urlparse(url if "://" in url else "https://" + url)
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    vid = None
    if host == "youtu.be":
        vid = parsed.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com"):
        if parsed.path == "/watch":
            vid = parse_qs(parsed.query).get("v", [None])[0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
                vid = parts[1]
    if not vid or not ID_RE.match(vid):
        raise ValueError("Invalid YouTube URL")
    return vid


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def fetch_transcript(video_id: str, languages=("en", "te", "hi")) -> list[dict]:
    """Fetch captions as [{'text', 'start'}]. Raises TranscriptError with a friendly message."""
    from youtube_transcript_api import YouTubeTranscriptApi

    api = YouTubeTranscriptApi()
    try:
        try:
            fetched = api.fetch(video_id, languages=list(languages))
        except Exception:
            # preferred languages missing -> take whatever transcript exists
            transcripts = list(api.list(video_id))
            if not transcripts:
                raise
            fetched = transcripts[0].fetch()
    except Exception as e:  # library raises many specific errors
        raise TranscriptError(
            "Could not get a transcript for this video (captions may be disabled, "
            f"or the video is private/unavailable). Details: {type(e).__name__}"
        ) from e
    segments = [{"text": s.text.replace("\n", " ").strip(), "start": float(s.start)} for s in fetched]
    segments = [s for s in segments if s["text"]]
    if not segments:
        raise TranscriptError("This video's transcript is empty.")
    return segments


def chunk_transcript(segments: list[dict], max_chars: int = 900) -> list[dict]:
    """Group consecutive caption segments into chunks of about max_chars, keeping the start time."""
    chunks, buf, start = [], [], None
    size = 0
    for seg in segments:
        if start is None:
            start = seg["start"]
        buf.append(seg["text"])
        size += len(seg["text"]) + 1
        if size >= max_chars:
            chunks.append({"text": " ".join(buf), "start": start})
            buf, start, size = [], None, 0
    if buf:
        chunks.append({"text": " ".join(buf), "start": start})
    return chunks


def fetch_title(video_id: str) -> str:
    """Best-effort video title via YouTube oEmbed. Returns '' on any failure."""
    try:
        import httpx

        r = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            timeout=5,
        )
        return r.json().get("title", "")[:300] if r.status_code == 200 else ""
    except Exception:
        return ""
