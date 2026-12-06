import json
from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Response
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import schemas
from .auth import create_token, get_current_user, hash_password, verify_password
from .config import ENV_PATH, settings
from .db import Chat, Note, SessionLocal, User, Video, get_db, init_db
from .services import llm, rag, transcript, tts


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    print(f"[VidAsk] .env: {ENV_PATH} (exists: {ENV_PATH.exists()}) | Gemini key loaded: {bool(settings.gemini_api_key)}")
    yield


app = FastAPI(title="YouTube Q&A Assistant", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok", "gemini_key_loaded": bool(settings.gemini_api_key), "model": settings.gemini_model}


# ---------- auth ----------
@app.post("/auth/register", response_model=schemas.TokenOut, status_code=201)
def register(body: schemas.RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Email already registered")
    user = User(name=body.name, email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return {"access_token": create_token(user.id)}


@app.post("/auth/login", response_model=schemas.TokenOut)
def login(body: schemas.Credentials, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    return {"access_token": create_token(user.id)}


@app.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "name": user.name, "email": user.email}


# Logout is client-side: the frontend deletes the token (JWTs are stateless).


# ---------- videos ----------
def _own_video(db: Session, user: User, video_id: int) -> Video:
    video = db.get(Video, video_id)
    if not video or video.user_id != user.id:  # user-wise data isolation
        raise HTTPException(404, "Video not found")
    return video


def _update(video_id: int, **fields) -> None:
    with SessionLocal() as db:
        video = db.get(Video, video_id)
        if video:
            for k, v in fields.items():
                setattr(video, k, v)
            db.commit()


def process_video(video_id: int, youtube_id: str, language: str) -> None:
    """Background job: transcript -> (summary || embeddings). The UI polls the status."""
    try:
        title = transcript.fetch_title(youtube_id)
        _update(video_id, title=title)
        chunks = transcript.chunk_transcript(transcript.fetch_transcript(youtube_id))
        _update(video_id, transcript=json.dumps(chunks))
    except transcript.TranscriptError as e:
        _update(video_id, status="failed", error=str(e))
        return
    except Exception as e:
        _update(video_id, status="failed", error=f"Unexpected error: {type(e).__name__}: {e}")
        return

    _update(video_id, stage="Writing summary and preparing Q&A")
    errors: list[str] = []

    def do_summary():
        try:
            _update(video_id, summary=llm.summarize(chunks, language))
        except Exception as e:
            errors.append(str(e))

    def do_index():
        try:
            rag.index_chunks(video_id, chunks)
            _update(video_id, indexed=True)
        except Exception as e:
            errors.append(f"Could not prepare Q&A: {type(e).__name__}: {e}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        for f in [pool.submit(do_summary), pool.submit(do_index)]:
            f.result()
    if errors:
        _update(video_id, status="failed", error=" | ".join(errors), stage="")
    else:
        _update(video_id, status="ready", stage="")


@app.post("/videos", response_model=schemas.VideoOut, status_code=201)
def add_video(
    body: schemas.VideoCreate,
    tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        yt_id = transcript.extract_video_id(body.url)
    except ValueError as e:
        raise HTTPException(422, str(e))
    video = Video(
        user_id=user.id, youtube_id=yt_id, language=body.language, status="processing", stage="Fetching transcript"
    )
    db.add(video)
    db.commit()
    tasks.add_task(process_video, video.id, yt_id, body.language)
    return video


@app.get("/videos", response_model=list[schemas.VideoOut])
def list_videos(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(Video).where(Video.user_id == user.id).order_by(Video.id.desc())
    return db.scalars(q).all()


@app.get("/videos/{video_id}", response_model=schemas.VideoOut)
def get_video(video_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _own_video(db, user, video_id)


@app.delete("/videos/{video_id}", status_code=204)
def delete_video(video_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    video = _own_video(db, user, video_id)
    db.delete(video)
    db.commit()
    rag.delete_index(video_id)


@app.get("/videos/{video_id}/chats", response_model=list[schemas.ChatOut])
def chat_history(video_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _own_video(db, user, video_id).chats


ERROR_MARK = "\n[[ERROR]]"


def _answer_context(video: Video, question: str, history: list[tuple[str, str]]):
    """Short/medium videos: send the WHOLE transcript (most accurate).
    Long videos: retrieve the best chunks with RAG. Follow-up questions reuse the previous question."""
    chunks = json.loads(video.transcript) if video.transcript else []
    if chunks and sum(len(c["text"]) for c in chunks) <= settings.full_context_chars:
        return chunks, True
    query = question
    prev = [c for r, c in history if r == "user"]
    if prev and len(question.split()) < 8:
        query = f"{prev[-1]} {question}"
    return rag.search(video.id, query, k=10), False


@app.post("/videos/{video_id}/ask")
def ask(
    video_id: int,
    body: schemas.AskIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Streams the answer as plain text so the UI can show it while it is being written."""
    video = _own_video(db, user, video_id)
    if video.status == "failed":
        raise HTTPException(409, "This video could not be processed.")
    if not video.indexed:
        raise HTTPException(409, "Q&A is still being prepared. Please wait a moment.")
    history = [(c.role, c.content) for c in video.chats]
    try:
        context, full = _answer_context(video, body.question, history)
        pieces = llm.stream_answer(body.question, context, history, video.summary, body.voice, full=full)
    except llm.LLMError as e:
        raise HTTPException(503 if e.busy else 502, str(e))

    vid, question = video.id, body.question

    def generate():
        parts = []
        try:
            for piece in pieces:
                parts.append(piece)
                yield piece
        except llm.LLMError as e:
            yield ERROR_MARK + str(e)
            return
        except Exception as e:
            yield ERROR_MARK + f"Answer was interrupted ({type(e).__name__}). Please try again."
            return
        with SessionLocal() as s:  # saved only when the answer completed
            s.add(Chat(video_id=vid, role="user", content=question))
            s.add(Chat(video_id=vid, role="assistant", content="".join(parts)))
            s.commit()

    return StreamingResponse(generate(), media_type="text/plain; charset=utf-8")


@app.post("/tts")
async def text_to_speech(body: schemas.TTSIn, user: User = Depends(get_current_user)):
    try:
        audio = await tts.synthesize(body.text, body.lang)
    except Exception as e:
        raise HTTPException(502, f"Voice service unavailable ({type(e).__name__})")
    return Response(content=audio, media_type="audio/mpeg")


@app.delete("/videos/{video_id}/chats", status_code=204)
def clear_chat(video_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    video = _own_video(db, user, video_id)
    for c in list(video.chats):
        db.delete(c)
    db.commit()


# ---------- notes ----------
def _own_note(db: Session, user: User, video_id: int, note_id: int) -> Note:
    video = _own_video(db, user, video_id)
    note = db.get(Note, note_id)
    if not note or note.video_id != video.id:
        raise HTTPException(404, "Note not found")
    return note


@app.get("/videos/{video_id}/notes", response_model=list[schemas.NoteOut])
def list_notes(video_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _own_video(db, user, video_id).notes


@app.post("/videos/{video_id}/notes", response_model=schemas.NoteOut, status_code=201)
def add_note(
    video_id: int, body: schemas.NoteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    video = _own_video(db, user, video_id)
    note = Note(video_id=video.id, content=body.content.strip())
    db.add(note)
    db.commit()
    return note


@app.put("/videos/{video_id}/notes/{note_id}", response_model=schemas.NoteOut)
def edit_note(
    video_id: int,
    note_id: int,
    body: schemas.NoteIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = _own_note(db, user, video_id, note_id)
    note.content = body.content.strip()
    db.commit()
    return note


@app.delete("/videos/{video_id}/notes/{note_id}", status_code=204)
def delete_note(
    video_id: int, note_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    db.delete(_own_note(db, user, video_id, note_id))
    db.commit()


@app.get("/notes", response_model=list[schemas.NoteWithVideo])
def all_notes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every note the user wrote, newest first, with the video it belongs to."""
    rows = db.execute(
        select(Note, Video).join(Video, Note.video_id == Video.id).where(Video.user_id == user.id).order_by(Note.id.desc())
    ).all()
    return [
        {**schemas.NoteOut.model_validate(n).model_dump(), "video_title": v.title or v.youtube_id, "youtube_id": v.youtube_id}
        for n, v in rows
    ]
