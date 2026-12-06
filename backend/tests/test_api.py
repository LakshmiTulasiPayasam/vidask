import pytest
from fastapi.testclient import TestClient

from app import main
from app.db import Base, engine
from app.services import llm, rag, transcript


@pytest.fixture()
def client(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    segs = [{"text": "hello world this is a test video", "start": 0.0}]
    monkeypatch.setattr(transcript, "fetch_transcript", lambda vid: segs)
    monkeypatch.setattr(transcript, "fetch_title", lambda vid: "Test Video")
    monkeypatch.setattr(llm, "summarize", lambda chunks, language="auto": "SUMMARY")
    monkeypatch.setattr(
        llm, "stream_answer", lambda q, hits, hist, summary="", voice=False, full=False: iter(["ANSWER ", f"to {q}"])
    )
    store = {}
    monkeypatch.setattr(rag, "index_chunks", lambda vid, chunks: store.__setitem__(vid, chunks))
    monkeypatch.setattr(rag, "search", lambda vid, q, k=5: store.get(vid, []))
    monkeypatch.setattr(rag, "delete_index", lambda vid: store.pop(vid, None))
    with TestClient(main.app) as c:
        yield c


def signup(client, email="a@example.com"):
    r = client.post(
        "/auth/register",
        json={"name": "Test User", "email": email, "password": "password123", "confirm_password": "password123"},
    )
    assert r.status_code == 201
    return {"Authorization": "Bearer " + r.json()["access_token"]}


URL = "https://youtu.be/dQw4w9WgXcQ"


def test_register_login_me(client):
    h = signup(client)
    assert client.get("/auth/me", headers=h).json()["email"] == "a@example.com"
    assert client.post("/auth/login", json={"email": "a@example.com", "password": "password123"}).status_code == 200
    assert client.post("/auth/login", json={"email": "a@example.com", "password": "wrongpass1"}).status_code == 401
    dup = {"name": "Dup", "email": "A@example.com", "password": "password123", "confirm_password": "password123"}
    assert client.post("/auth/register", json=dup).status_code == 409
    assert client.get("/auth/me", headers=h).json()["name"] == "Test User"


def test_protected_routes_need_token(client):
    assert client.get("/videos").status_code == 401
    assert client.post("/videos", json={"url": URL}).status_code == 401
    assert client.post("/tts", json={"text": "hi"}).status_code == 401
    assert client.get("/videos", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_password_is_hashed(client):
    signup(client)
    from app.db import SessionLocal, User

    with SessionLocal() as db:
        assert db.query(User).first().password_hash != "password123"


def test_video_flow(client):
    h = signup(client)
    r = client.post("/videos", json={"url": URL, "language": "te"}, headers=h)
    assert r.status_code == 201 and r.json()["status"] == "processing"
    vid = r.json()["id"]
    v = client.get(f"/videos/{vid}", headers=h).json()  # background job has finished
    assert (v["status"], v["summary"], v["title"], v["indexed"], v["language"]) == ("ready", "SUMMARY", "Test Video", True, "te")
    a = client.post(f"/videos/{vid}/ask", json={"question": "what is it?"}, headers=h)
    assert a.status_code == 200 and a.text == "ANSWER to what is it?"
    chats = client.get(f"/videos/{vid}/chats", headers=h).json()
    assert [c["role"] for c in chats] == ["user", "assistant"]
    assert chats[1]["content"] == "ANSWER to what is it?"
    assert client.delete(f"/videos/{vid}", headers=h).status_code == 204
    assert client.get("/videos", headers=h).json() == []


def test_user_data_isolation(client):
    h1, h2 = signup(client, "a@example.com"), signup(client, "b@example.com")
    vid = client.post("/videos", json={"url": URL}, headers=h1).json()["id"]
    assert client.get("/videos", headers=h2).json() == []
    assert client.get(f"/videos/{vid}", headers=h2).status_code == 404
    assert client.post(f"/videos/{vid}/ask", json={"question": "x"}, headers=h2).status_code == 404
    assert client.delete(f"/videos/{vid}", headers=h2).status_code == 404


def test_bad_url_rejected(client):
    h = signup(client)
    assert client.post("/videos", json={"url": "nonsense"}, headers=h).status_code == 422


def test_missing_transcript_marks_failed(client, monkeypatch):
    h = signup(client)

    def boom(vid):
        raise transcript.TranscriptError("no captions")

    monkeypatch.setattr(transcript, "fetch_transcript", boom)
    vid = client.post("/videos", json={"url": URL}, headers=h).json()["id"]
    v = client.get(f"/videos/{vid}", headers=h).json()
    assert v["status"] == "failed" and "no captions" in v["error"]
    assert client.post(f"/videos/{vid}/ask", json={"question": "x"}, headers=h).status_code == 409


def test_llm_busy_returns_503(client, monkeypatch):
    h = signup(client)
    vid = client.post("/videos", json={"url": URL}, headers=h).json()["id"]

    def busy(*a, **k):
        raise llm.LLMError("busy", busy=True)

    monkeypatch.setattr(llm, "stream_answer", busy)
    assert client.post(f"/videos/{vid}/ask", json={"question": "x"}, headers=h).status_code == 503
    assert client.get(f"/videos/{vid}/chats", headers=h).json() == []  # nothing saved on failure


def test_mid_stream_error_is_reported(client, monkeypatch):
    h = signup(client)
    vid = client.post("/videos", json={"url": URL}, headers=h).json()["id"]

    def broken(*a, **k):
        yield "partial"
        raise RuntimeError("boom")

    monkeypatch.setattr(llm, "stream_answer", broken)
    r = client.post(f"/videos/{vid}/ask", json={"question": "x"}, headers=h)
    assert "[[ERROR]]" in r.text and r.text.startswith("partial")
    assert client.get(f"/videos/{vid}/chats", headers=h).json() == []


def test_tts_endpoint(client, monkeypatch):
    h = signup(client)

    async def fake(text, lang):
        return b"MP3DATA"

    monkeypatch.setattr(main.tts, "synthesize", fake)
    r = client.post("/tts", json={"text": "hello", "lang": "te-IN"}, headers=h)
    assert r.status_code == 200 and r.content == b"MP3DATA" and r.headers["content-type"] == "audio/mpeg"


def test_signup_validation(client):
    base = {"name": "Tulasi", "email": "t@example.com", "password": "password123", "confirm_password": "password123"}
    assert client.post("/auth/register", json={**base, "confirm_password": "different123"}).status_code == 422
    assert client.post("/auth/register", json={**base, "password": "onlyletters", "confirm_password": "onlyletters"}).status_code == 422
    assert client.post("/auth/register", json={**base, "password": "12345678", "confirm_password": "12345678"}).status_code == 422
    assert client.post("/auth/register", json={**base, "name": "a"}).status_code == 422
    assert client.post("/auth/register", json={**base, "email": "not-an-email"}).status_code == 422
    assert client.post("/auth/register", json=base).status_code == 201


def test_notes_crud_and_history_counts(client):
    h = signup(client)
    vid = client.post("/videos", json={"url": URL}, headers=h).json()["id"]
    n = client.post(f"/videos/{vid}/notes", json={"content": "  [01:05] remember this  "}, headers=h)
    assert n.status_code == 201 and n.json()["content"] == "[01:05] remember this"
    nid = n.json()["id"]
    client.post(f"/videos/{vid}/notes", json={"content": "second"}, headers=h)
    client.post(f"/videos/{vid}/ask", json={"question": "hi"}, headers=h)
    v = client.get("/videos", headers=h).json()[0]
    assert (v["note_count"], v["chat_count"]) == (2, 2)
    assert client.put(f"/videos/{vid}/notes/{nid}", json={"content": "edited"}, headers=h).json()["content"] == "edited"
    assert [x["content"] for x in client.get(f"/videos/{vid}/notes", headers=h).json()] == ["edited", "second"]
    allnotes = client.get("/notes", headers=h).json()
    assert len(allnotes) == 2 and allnotes[0]["video_title"] == "Test Video"
    assert client.delete(f"/videos/{vid}/notes/{nid}", headers=h).status_code == 204
    assert len(client.get(f"/videos/{vid}/notes", headers=h).json()) == 1
    assert client.post(f"/videos/{vid}/notes", json={"content": ""}, headers=h).status_code == 422
    assert client.delete(f"/videos/{vid}/chats", headers=h).status_code == 204
    assert client.get(f"/videos/{vid}/chats", headers=h).json() == []


def test_notes_are_private(client):
    h1, h2 = signup(client, "a@example.com"), signup(client, "b@example.com")
    vid = client.post("/videos", json={"url": URL}, headers=h1).json()["id"]
    nid = client.post(f"/videos/{vid}/notes", json={"content": "secret"}, headers=h1).json()["id"]
    assert client.get(f"/videos/{vid}/notes", headers=h2).status_code == 404
    assert client.post(f"/videos/{vid}/notes", json={"content": "x"}, headers=h2).status_code == 404
    assert client.put(f"/videos/{vid}/notes/{nid}", json={"content": "x"}, headers=h2).status_code == 404
    assert client.delete(f"/videos/{vid}/notes/{nid}", headers=h2).status_code == 404
    assert client.get("/notes", headers=h2).json() == []
    assert client.delete(f"/videos/{vid}/chats", headers=h2).status_code == 404


def test_short_video_gets_full_transcript_long_video_uses_rag(client, monkeypatch):
    h = signup(client)
    seen = {}

    def spy(q, hits, hist, summary="", voice=False, full=False):
        seen.update(full=full, n=len(hits))
        return iter(["ok"])

    monkeypatch.setattr(llm, "stream_answer", spy)
    vid = client.post("/videos", json={"url": URL}, headers=h).json()["id"]
    client.post(f"/videos/{vid}/ask", json={"question": "q"}, headers=h)
    assert seen["full"] is True  # short video -> whole transcript

    monkeypatch.setattr(main.settings, "full_context_chars", 5)  # pretend the video is long
    monkeypatch.setattr(rag, "search", lambda v, q, k=5: [{"text": "x", "start": 0.0}] * 3)
    client.post(f"/videos/{vid}/ask", json={"question": "q"}, headers=h)
    assert seen == {"full": False, "n": 3}


def test_follow_up_question_reuses_previous_question_for_retrieval(client, monkeypatch):
    h = signup(client)
    vid = client.post("/videos", json={"url": URL}, headers=h).json()["id"]
    monkeypatch.setattr(main.settings, "full_context_chars", 5)
    queries = []
    monkeypatch.setattr(rag, "search", lambda v, q, k=5: queries.append(q) or [])
    client.post(f"/videos/{vid}/ask", json={"question": "What is auto configuration in Spring Boot?"}, headers=h)
    client.post(f"/videos/{vid}/ask", json={"question": "why is it useful?"}, headers=h)
    assert "auto configuration" in queries[1] and queries[1].endswith("why is it useful?")


def test_old_database_is_migrated(tmp_path):
    """A DB created by the previous version (no name / transcript / notes) must keep working."""
    import sqlite3, subprocess, sys, textwrap

    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(255), password_hash VARCHAR(255), created_at DATETIME);"
        "CREATE TABLE videos (id INTEGER PRIMARY KEY, user_id INTEGER, youtube_id VARCHAR(20), title VARCHAR(300), language VARCHAR(10),"
        " summary TEXT, status VARCHAR(12), stage VARCHAR(60), error TEXT, indexed BOOLEAN, created_at DATETIME);"
        "INSERT INTO users VALUES (1,'old@example.com','x','2026-01-01');"
        "INSERT INTO videos VALUES (1,1,'dQw4w9WgXcQ','T','auto','S','ready','','',1,'2026-01-01');"
    )
    con.commit(); con.close()
    code = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {str(__import__('os').path.dirname(__import__('os').path.dirname(__file__)))!r})
        os.environ['DATABASE_URL'] = 'sqlite:///{db}'
        from app.db import init_db, SessionLocal, User, Video
        init_db()
        with SessionLocal() as s:
            u = s.get(User, 1); v = s.get(Video, 1)
            print(repr(u.name), repr(v.transcript), v.note_count, v.chat_count)
    """)
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "'' '' 0 0"
