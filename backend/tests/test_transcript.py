import pytest

from app.services.transcript import chunk_transcript, extract_video_id, fmt_time

ID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={ID}",
        f"https://www.youtube.com/watch?v={ID}&t=30s",
        f"https://youtu.be/{ID}?si=abc",
        f"https://youtube.com/shorts/{ID}",
        f"https://m.youtube.com/embed/{ID}",
        ID,
    ],
)
def test_extract_video_id(url):
    assert extract_video_id(url) == ID


@pytest.mark.parametrize("url", ["https://example.com/watch?v=" + ID, "hello", "https://youtube.com/watch?v=short"])
def test_extract_video_id_invalid(url):
    with pytest.raises(ValueError):
        extract_video_id(url)


def test_fmt_time():
    assert fmt_time(65) == "01:05"
    assert fmt_time(3725) == "1:02:05"


def test_chunking_keeps_start_and_all_text():
    segs = [{"text": f"word{i} " * 5, "start": float(i * 10)} for i in range(40)]
    chunks = chunk_transcript(segs, max_chars=200)
    assert chunks[0]["start"] == 0.0
    assert len(chunks) > 1
    assert sum(len(c["text"].split()) for c in chunks) == sum(len(s["text"].split()) for s in segs)
