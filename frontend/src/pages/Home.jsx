import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api.js";

const LANGS = [["auto", "Same as video"], ["en", "English"], ["te", "Telugu"], ["hi", "Hindi"]];

export default function Home() {
  const [url, setUrl] = useState("");
  const [language, setLanguage] = useState("auto");
  const [videos, setVideos] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const load = () => api.videos().then(setVideos).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  // keep the list fresh while something is still processing
  useEffect(() => {
    if (!videos.some((v) => v.status === "processing")) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [videos]);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const v = await api.addVideo(url, language);
      navigate(`/video/${v.id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const remove = async (id) => {
    if (!confirm("Delete this video and its chat?")) return;
    try { await api.removeVideo(id); load(); } catch (e) { setError(e.message); }
  };

  return (
    <>
      <form className="card" onSubmit={submit}>
        <div className="row">
          <input placeholder="Paste a YouTube link" value={url} onChange={(e) => setUrl(e.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Starting..." : "Summarize"}</button>
        </div>
        <label className="row small muted lang">
          Summary language
          <select value={language} onChange={(e) => setLanguage(e.target.value)}>
            {LANGS.map(([c, n]) => <option key={c} value={c}>{n}</option>)}
          </select>
        </label>
      </form>
      {error && <p className="error" role="alert">{error}</p>}

      <h2>Your videos</h2>
      {videos.length === 0 && <p className="muted">No videos yet. Paste a link above.</p>}
      <ul className="list">
        {videos.map((v) => (
          <li key={v.id} className="card row between">
            <Link to={`/video/${v.id}`} className="vid">
              <img src={`https://i.ytimg.com/vi/${v.youtube_id}/mqdefault.jpg`} alt="" width="120" />
              <span>
                <strong>{v.title || v.youtube_id}</strong>
                <small className="muted">
                  {v.status === "processing" ? "Processing..." : v.status === "failed" ? "Failed" : new Date(v.created_at).toLocaleString()}
                </small>
                <span className="badges">
                  <span className="badge">💬 {v.chat_count} {v.chat_count === 1 ? "message" : "messages"}</span>
                  <span className="badge">📝 {v.note_count} {v.note_count === 1 ? "note" : "notes"}</span>
                </span>
              </span>
            </Link>
            <button className="link danger" onClick={() => remove(v.id)}>Delete</button>
          </li>
        ))}
      </ul>
    </>
  );
}
