# VidAsk - YouTube Summarizer and Voice Q&A (RAG)

Paste a YouTube link, get a timestamped summary, then ask questions by text or voice.
Voice question -> voice answer.

## Stack
- **Backend:** Python, FastAPI, SQLAlchemy (SQLite), JWT auth + bcrypt
- **RAG:** youtube-transcript-api -> chunking -> Chroma embeddings -> Gemini (streamed answers)
- **Voice:** browser speech recognition for input, edge-tts neural voices for output (browser voice fallback)
- **Frontend:** React (Vite), Web Speech API for voice (Chrome/Edge)

## Run locally (Windows quick way)
Double-click `backend\run.bat`, then `frontend\run.bat` (two windows). Put your key in `backend\.env` first.
Check http://localhost:8000/health : it must show `"gemini_key_loaded": true`.

## Run locally (manual)
Backend (needs a free Gemini key from https://aistudio.google.com):
```
cd backend
python -m venv venv && venv\Scripts\activate      # Windows  (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env                            # Mac/Linux: cp .env.example .env
# edit .env: set GEMINI_API_KEY and a long random JWT_SECRET
uvicorn app.main:app --reload
```
Frontend (new terminal):
```
cd frontend
copy .env.example .env      # Mac/Linux: cp
npm install
npm run dev
```
Open http://localhost:5173. API docs: http://localhost:8000/docs

## Tests
```
cd backend && pytest
```

## How it works
1. `POST /videos` returns immediately; a background job fetches captions, chunks them (~900 chars, keeping start times), then writes a concept-style summary and builds the Chroma index in parallel. The UI polls `GET /videos/{id}` for status.
2. `POST /videos/{id}/ask` retrieves the top 5 chunks, adds the summary, and streams a Gemini answer grounded only in them (says so when the video does not cover the question). Click a `[mm:ss]` to seek the player.
3. Gemini calls retry on 503/429 with backoff, then fall back to other flash models (auto-discovered), so a retired model name does not break the app.
4. Every video/chat row has a `user_id`; other users get 404 (data isolation).
5. Logout = frontend deletes the JWT (tokens are stateless, expire after 2 hours).

## Known limits / next steps
- Videos without captions return a clear error. Next step: download audio and transcribe with Whisper.
- Free Gemini tier has rate limits. Model name is set by `GEMINI_MODEL` in `.env`; change it if Google retires it.
- Telugu voice quality depends on your browser/OS voices.
- Ideas: Docker Compose, GitHub Actions running pytest, deploy (Render + Netlify), refresh tokens.
