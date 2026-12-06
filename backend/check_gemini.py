"""Run from the backend folder:  python check_gemini.py
Tests your key against the available Gemini models and tells you which one to put in .env"""
import time

from app.config import ENV_PATH, settings

print(".env path:", ENV_PATH, "| exists:", ENV_PATH.exists())
print("key loaded:", bool(settings.gemini_api_key), "| GEMINI_MODEL in .env:", settings.gemini_model)
if not settings.gemini_api_key:
    raise SystemExit("No key loaded. Fix .env first.")

from google import genai

client = genai.Client(api_key=settings.gemini_api_key)

names = []
try:
    for m in client.models.list():
        n = (m.name or "").removeprefix("models/")
        actions = getattr(m, "supported_actions", None) or []
        if "gemini" in n and (not actions or "generateContent" in actions):
            if not any(w in n for w in ("image", "tts", "live", "audio", "embedding", "robotics", "computer")):
                names.append(n)
except Exception as e:
    print("Could not list models:", type(e).__name__, str(e)[:300])

names = sorted(set(names), reverse=True)
if settings.gemini_model not in names:
    names.insert(0, settings.gemini_model)
print(f"\nTesting {len(names)} models (this takes a minute)...\n")

working = []
for n in names:
    t = time.time()
    try:
        r = client.models.generate_content(model=n, contents="Reply with the single word: ok")
        print(f"WORKS   {n:40s} {time.time() - t:4.1f}s  -> {(r.text or '').strip()[:20]}")
        working.append(n)
    except Exception as e:
        code = getattr(e, "code", "?")
        msg = str(e).replace("\n", " ")[:110]
        print(f"FAILED  {n:40s} code={code}  {msg}")
    time.sleep(1.5)

print()
if working:
    print("Put this in backend\\.env :")
    print("GEMINI_MODEL=" + working[0])
    if len(working) > 1:
        print("GEMINI_FALLBACK_MODELS=" + ",".join(working[1:3]))
else:
    print("No model worked. Look at the codes above:")
    print(" 429 = free quota used up (wait, or create the key in a new project)")
    print(" 503 = Google overloaded (try again in a few minutes)")
    print(" 400/403 = key problem (create a new key at aistudio.google.com)")
