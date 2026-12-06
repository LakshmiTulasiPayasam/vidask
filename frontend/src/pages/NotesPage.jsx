import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api.js";
import { downloadMarkdown } from "../NotesPanel.jsx";
import Rich from "../Rich.jsx";

// Every note from every video, grouped by video
export default function NotesPage() {
  const [notes, setNotes] = useState(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const navigate = useNavigate();

  useEffect(() => { api.allNotes().then(setNotes).catch((e) => setError(e.message)); }, []);

  const groups = useMemo(() => {
    const term = q.trim().toLowerCase();
    const map = new Map();
    for (const n of notes || []) {
      if (term && !(n.content + n.video_title).toLowerCase().includes(term)) continue;
      if (!map.has(n.video_id)) map.set(n.video_id, { id: n.video_id, title: n.video_title, yt: n.youtube_id, items: [] });
      map.get(n.video_id).items.push(n);
    }
    return [...map.values()];
  }, [notes, q]);

  const remove = async (n) => {
    if (!confirm("Delete this note?")) return;
    try {
      await api.removeNote(n.video_id, n.id);
      setNotes((all) => all.filter((x) => x.id !== n.id));
    } catch (e) { setError(e.message); }
  };

  const exportAll = () =>
    downloadMarkdown(
      "vidask_notes.md",
      groups.map((g) => `# ${g.title}\n\n` + g.items.map((n) => `- ${n.content.replace(/\n/g, "\n  ")}`).join("\n\n")).join("\n\n")
    );

  return (
    <>
      <div className="row between wrap">
        <h1 className="vtitle">My Notes</h1>
        {groups.length > 0 && <button className="ghost" onClick={exportAll}>⬇ Download all (.md)</button>}
      </div>
      <input className="search" placeholder="Search your notes..." value={q} onChange={(e) => setQ(e.target.value)} />
      {error && <p className="error" role="alert">{error}</p>}
      {notes === null && !error && <p className="muted">Loading...</p>}
      {notes && notes.length === 0 && <p className="muted">No notes yet. Open a video and add notes in the Notes tab.</p>}
      {notes && notes.length > 0 && groups.length === 0 && <p className="muted">No notes match your search.</p>}
      {groups.map((g) => (
        <section key={g.id} className="card">
          <Link to={`/video/${g.id}`} className="vid">
            <img src={`https://i.ytimg.com/vi/${g.yt}/mqdefault.jpg`} alt="" width="96" />
            <strong>{g.title}</strong>
          </Link>
          <div className="note-list">
            {g.items.map((n) => (
              <div key={n.id} className="note">
                <Rich text={n.content} onSeek={(sec) => navigate(`/video/${n.video_id}?t=${sec}`)} />
                <div className="row between note-foot">
                  <small className="muted">{new Date(n.updated_at).toLocaleString()}</small>
                  <button className="link danger" onClick={() => remove(n)}>Delete</button>
                </div>
              </div>
            ))}
          </div>
        </section>
      ))}
    </>
  );
}
