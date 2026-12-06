from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), default="")
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    videos: Mapped[list["Video"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Video(Base):
    __tablename__ = "videos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    youtube_id: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300), default="")
    language: Mapped[str] = mapped_column(String(10), default="auto")
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="processing")  # processing | ready | failed
    stage: Mapped[str] = mapped_column(String(60), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    transcript: Mapped[str] = mapped_column(Text, default="")  # JSON list of {text, start} chunks
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    user: Mapped[User] = relationship(back_populates="videos")
    chats: Mapped[list["Chat"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="Chat.id"
    )
    notes: Mapped[list["Note"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="Note.id"
    )

    @property
    def chat_count(self) -> int:
        return len(self.chats)

    @property
    def note_count(self) -> int:
        return len(self.notes)


class Chat(Base):
    __tablename__ = "chats"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))  # "user" or "assistant"
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    video: Mapped[Video] = relationship(back_populates="chats")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), index=True)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    video: Mapped[Video] = relationship(back_populates="notes")


def _migrate():
    """Add columns introduced after the first version (SQLite create_all does not alter tables)."""
    tables = inspect(engine).get_table_names()
    if "users" in tables and "name" not in {c["name"] for c in inspect(engine).get_columns("users")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN name VARCHAR(100) DEFAULT ''"))
    if "videos" not in tables:
        return
    have = {c["name"] for c in inspect(engine).get_columns("videos")}
    adds = {
        "transcript": "TEXT DEFAULT ''",
        "title": "VARCHAR(300) DEFAULT ''",
        "language": "VARCHAR(10) DEFAULT 'auto'",
        "status": "VARCHAR(12) DEFAULT 'ready'",
        "stage": "VARCHAR(60) DEFAULT ''",
        "error": "TEXT DEFAULT ''",
        "indexed": "BOOLEAN DEFAULT 1",
    }
    with engine.begin() as conn:
        for name, ddl in adds.items():
            if name not in have:
                conn.execute(text(f"ALTER TABLE videos ADD COLUMN {name} {ddl}"))


def init_db():
    _migrate()
    Base.metadata.create_all(engine)
    with SessionLocal() as db:  # jobs interrupted by a restart can never finish
        for v in db.query(Video).filter(Video.status == "processing"):
            v.status, v.error = "failed", "Processing was interrupted. Please add the video again."
        db.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
