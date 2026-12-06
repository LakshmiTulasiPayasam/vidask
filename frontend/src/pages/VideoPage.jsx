import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import NotesPanel from "../NotesPanel.jsx";
import Rich, { TS } from "../Rich.jsx";

const LANGS = [["en-IN", "English"], ["te-IN", "Telugu"], ["hi-IN", "Hindi"]];
const speakable = (t) => t.replace(TS, "").replace(/[*#_`>-]/g, " ").replace(/\s+/g, " ").trim();

function pickVoice(lang) {
  const voices = window.speechSynthesis.getVoices().filter((v) => v.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase()));
  return voices.find((v) => /natural|neural|online|google/i.test(v.name)) || voices[0];
}

export default function VideoPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const [video, setVideo] = useState(null);
  const [chats, setChats] = useState([]);
  const [notes, setNotes] = useState([]);
  const [tab, setTab] = useState("chat");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [lang, setLang] = useState("en-IN");
  const iframeRef = useRef(null);
  const endRef = useRef(null);
  const abortRef = useRef(null);
  const audioRef = useRef(null);
  const recRef = useRef(null);
  const timeRef = useRef(0); // current playback time, reported by the YouTube player

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const canListen = !!SR;

  // load video (poll while processing), chat history and notes
  useEffect(() => {
    let stop = false;
    let timer;
    const tick = async () => {
      try {
        const v = await api.video(id);
        if (stop) return;
        setVideo(v);
        if (v.status === "processing") timer = setTimeout(tick, 2000);
      } catch (e) { if (!stop) setError(e.message); }
    };
    tick();
    api.chats(id).then(setChats).catch(() => {});
    api.notes(id).then(setNotes).catch(() => {});
    return () => { stop = true; clearTimeout(timer); stopAll(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [chats, tab]);
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(""), 2500); return () => clearTimeout(t); }, [toast]);

  // the YouTube player reports its time through postMessage once we send "listening"
  useEffect(() => {
    const onMsg = (e) => {
      if (!String(e.origin).includes("youtube.com")) return;
      try {
        const d = typeof e.data === "string" ? JSON.parse(e.data) : e.data;
        const t = d?.info?.currentTime;
        if (typeof t === "number") timeRef.current = t;
      } catch { /* ignore */ }
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, []);

  const command = useCallback((func, args = []) => {
    iframeRef.current?.contentWindow?.postMessage(JSON.stringify({ event: "command", func, args }), "*");
  }, []);

  const seek = useCallback((sec) => { command("seekTo", [sec, true]); command("playVideo"); }, [command]);

  const onPlayerLoad = () => {
    iframeRef.current?.contentWindow?.postMessage(JSON.stringify({ event: "listening", id: 1, channel: "widget" }), "*");
    const t = Number(params.get("t"));
    if (t) setTimeout(() => seek(t), 800); // opened from a timestamp in My Notes
  };

  function stopAll() {
    abortRef.current?.abort();
    recRef.current?.abort();
    window.speechSynthesis?.cancel();
    if (audioRef.current) { audioRef.current.pause(); audioRef.current = null; }
    setSpeaking(false);
    setListening(false);
  }

  const browserSpeak = (text) => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    const v = pickVoice(lang);
    if (v) u.voice = v;
    u.onend = u.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
  };

  const speak = async (text) => {
    const clean = speakable(text);
    if (!clean) return;
    setSpeaking(true);
    try {
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const url = await api.tts(clean, lang, ctrl.signal); // natural voice from the server
      const a = new Audio(url);
      audioRef.current = a;
      a.onended = a.onerror = () => setSpeaking(false);
      await a.play();
    } catch (e) {
      if (e.name === "AbortError") return;
      browserSpeak(clean); // fallback to the browser's own voice
    }
  };

  const send = async (question, viaVoice = false) => {
    if (!question.trim() || busy) return;
    stopAll();
    setError("");
    setBusy(true);
    setQ("");
    setChats((c) => [...c, { id: "tmp-u", role: "user", content: question }, { id: "tmp-a", role: "assistant", content: "" }]);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const full = await api.askStream(id, question, viaVoice, ctrl.signal, (t) =>
        setChats((c) => c.map((m) => (m.id === "tmp-a" ? { ...m, content: t } : m)))
      );
      const saved = await api.chats(id);
      setChats(saved);
      setVideo((v) => v && { ...v, chat_count: saved.length });
      if (viaVoice) speak(full);
    } catch (e) {
      setChats((c) => c.filter((m) => !String(m.id).startsWith("tmp")));
      if (e.name !== "AbortError") setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const mic = () => {
    stopAll();
    const rec = new SR();
    rec.lang = lang;
    rec.interimResults = true;
    rec.onresult = (e) => {
      const r = e.results[e.results.length - 1];
      setQ(r[0].transcript);
      if (r.isFinal) send(r[0].transcript, true);
    };
    rec.onerror = (e) => { if (e.error !== "aborted") setError(`Voice input error: ${e.error}`); };
    rec.onend = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  };

  const clearChat = async () => {
    if (!confirm("Delete the whole chat history for this video?")) return;
    try { await api.clearChats(id); setChats([]); setVideo((v) => v && { ...v, chat_count: 0 }); } catch (e) { setError(e.message); }
  };

  // ---- notes ----
  const setNoteList = (list) => { setNotes(list); setVideo((v) => v && { ...v, note_count: list.length }); };
  const addNote = async (content) => {
    try { const n = await api.addNote(id, content); setNoteList([...notes, n]); } catch (e) { setError(e.message); }
  };
  const editNote = async (nid, content) => {
    try { const n = await api.editNote(id, nid, content); setNotes(notes.map((x) => (x.id === nid ? n : x))); } catch (e) { setError(e.message); }
  };
  const deleteNote = async (nid) => {
    try { await api.removeNote(id, nid); setNoteList(notes.filter((x) => x.id !== nid)); } catch (e) { setError(e.message); }
  };
  const saveAnswer = async (index) => {
    const answer = chats[index];
    const question = chats.slice(0, index).reverse().find((m) => m.role === "user");
    await addNote(`**Q:** ${question?.content || ""}\n\n${answer.content}`);
    setToast("Saved to notes");
  };

  if (!video) return error ? <p className="error">{error}</p> : <p className="muted">Loading...</p>;

  const ready = video.indexed && video.status !== "failed";
  const working = busy || speaking || listening;

  return (
    <>
      <Link to="/" className="back">&larr; All videos</Link>
      <h1 className="vtitle">{video.title || video.youtube_id}</h1>
      <div className="two">
        <section>
          <div className="player">
            <iframe
              ref={iframeRef}
              onLoad={onPlayerLoad}
              src={`https://www.youtube.com/embed/${video.youtube_id}?enablejsapi=1&rel=0`}
              title="YouTube video"
              allow="autoplay; encrypted-media"
              allowFullScreen
            />
          </div>
          <h2>Summary</h2>
          <div className="card">
            {video.status === "failed" && <p className="error">{video.error}</p>}
            {video.summary ? <Rich text={video.summary} onSeek={seek} /> : (
              video.status === "processing" && <p className="muted"><span className="spin" /> {video.stage || "Working"}...</p>
            )}
          </div>
        </section>

        <section className="side">
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={tab === "chat"} className={`tab ${tab === "chat" ? "on" : ""}`} onClick={() => setTab("chat")}>
               Chat <span className="count">{video.chat_count}</span>
            </button>
            <button role="tab" aria-selected={tab === "notes"} className={`tab ${tab === "notes" ? "on" : ""}`} onClick={() => setTab("notes")}>
               Notes <span className="count">{notes.length}</span>
            </button>
          </div>

          {tab === "notes" ? (
            <NotesPanel
              title={video.title || video.youtube_id}
              notes={notes}
              onAdd={addNote}
              onEdit={editNote}
              onDelete={deleteNote}
              onSeek={seek}
              getTime={() => timeRef.current}
            />
          ) : (
            <div className="chat">
              <div className="row between">
                <select value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Voice language">
                  {LANGS.map(([c, n]) => <option key={c} value={c}>{n}</option>)}
                </select>
                {chats.length > 0 && <button className="link danger" onClick={clearChat}>Clear chat</button>}
              </div>
              <div className="messages">
                {chats.length === 0 && <p className="muted">Type a question or tap Mic. Your chat is saved with this video.</p>}
                {chats.map((m, i) => (
                  <div key={m.id} className={`msg ${m.role}`}>
                    {m.role === "assistant" && !m.content ? <span className="muted">Thinking...</span> : <Rich text={m.content} onSeek={seek} />}
                    {m.role === "assistant" && m.content && !String(m.id).startsWith("tmp") && (
                      <div className="msg-actions">
                        <button className="link small" onClick={() => speak(m.content)}>🔊 Listen</button>
                        <button className="link small" onClick={() => saveAnswer(i)}>📝 Save to notes</button>
                      </div>
                    )}
                  </div>
                ))}
                <div ref={endRef} />
              </div>
              {!ready && video.status === "processing" && (
                <p className="muted small">Preparing Q&A (first time it downloads a small model, this can take a few minutes)...</p>
              )}
              {error && <p className="error" role="alert">{error}</p>}
              <form className="row" onSubmit={(e) => { e.preventDefault(); send(q); }}>
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={listening ? "Listening..." : "Ask a question..."} disabled={!ready} />
                {canListen && !working && <button type="button" className="ghost" onClick={mic} disabled={!ready}>🎤 Mic</button>}
                {working ? (
                  <button type="button" className="primary rec" onClick={() => { stopAll(); setBusy(false); }}>Stop</button>
                ) : (
                  <button className="primary" disabled={!ready}>Send</button>
                )}
              </form>
              {!canListen && <p className="muted small">Voice input needs Chrome or Edge.</p>}
            </div>
          )}
          {tab === "notes" && error && <p className="error" role="alert">{error}</p>}
        </section>
      </div>
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
