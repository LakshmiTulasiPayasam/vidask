from datetime import datetime
from typing import Literal

import re

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    confirm_password: str

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return " ".join(v.split())

    @field_validator("password")
    @classmethod
    def _strength(cls, v):
        if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
            raise ValueError("Password must contain at least one letter and one number")
        return v

    @model_validator(mode="after")
    def _match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class NoteIn(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


class NoteOut(BaseModel):
    id: int
    video_id: int
    content: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class NoteWithVideo(NoteOut):
    video_title: str
    youtube_id: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class VideoCreate(BaseModel):
    url: str
    language: Literal["auto", "en", "te", "hi"] = "auto"


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    voice: bool = False  # short spoken-style answer


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    lang: str = "en-IN"


class ChatOut(BaseModel):
    id: int
    role: str
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}


class VideoOut(BaseModel):
    id: int
    youtube_id: str
    title: str
    language: str
    summary: str
    status: str
    stage: str
    error: str
    indexed: bool
    chat_count: int
    note_count: int
    created_at: datetime

    model_config = {"from_attributes": True}
