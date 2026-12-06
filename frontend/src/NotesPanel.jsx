import { useRef, useState } from "react";
import Rich from "./Rich.jsx";

export const fmtTime = (sec) => {
  const s = Math.floor(sec || 0);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const mm = String(m).padStart(2, "0"), ss = String(r).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
};

export function downloadMarkdown(filename, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// Notes for one video: add, edit, delete, insert current video time, download.
export default function NotesPanel({ title, notes, onAdd, onEdit, onDelete, onSeek, getTime }) {
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(null); // {id, text}
  const [busy, setBusy] = useState(false);
  const boxRef = useRef(null);

  const add = async () => {
    if (!text.trim() || busy) return;
    setBusy(true);
    try { await onAdd(text); setText(""); } finally { setBusy(false); }
  };

  const insertTime = () => {
    const stamp = `[${fmtTime(getTime())}] `;
    const el = boxRef.current;
    const pos = el ? el.selectionStart : text.length;
    setText(text.slice(0, pos) + stamp + text.slice(pos));
    el?.focus();
  };

  const download = () =>
    downloadMarkdown(
      `${(title || "notes").replace(/[^\w-]+/g, "_")}_notes.md`,
      `# ${title}\n\n` + notes.map((n) => `- ${n.content.replace(/\n/g, "\n  ")}`).join("\n\n")
    );

  return (
    <div className="notes">
      <textarea
        ref={boxRef}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) add(); }}
        placeholder="Write a note about this video... (Ctrl+Enter to save)"
        rows={3}
      />
      <div className="row between">
        <button type="button" className="ghost" onClick={insertTime} title="Adds the current video time, e.g. [02:15]">⏱ Insert time</button>
        <button className="primary" onClick={add} disabled={busy || !text.trim()}>Add note</button>
      </div>

      <div className="note-list">
        {notes.length === 0 && <p className="muted">No notes yet. Your notes are saved with this video.</p>}
        {notes.map((n) => (
          <div key={n.id} className="note">
            {editing?.id === n.id ? (
              <>
                <textarea value={editing.text} rows={3} onChange={(e) => setEditing({ ...editing, text: e.target.value })} />
                <div className="row">
                  <button className="primary" disabled={!editing.text.trim()} onClick={async () => { await onEdit(n.id, editing.text); setEditing(null); }}>Save</button>
                  <button className="ghost" onClick={() => setEditing(null)}>Cancel</button>
                </div>
              </>
            ) : (
              <>
                <Rich text={n.content} onSeek={onSeek} />
                <div className="row between note-foot">
                  <small className="muted">{new Date(n.updated_at).toLocaleString()}</small>
                  <span>
                    <button className="link" onClick={() => setEditing({ id: n.id, text: n.content })}>Edit</button>
                    <button className="link danger" onClick={() => confirm("Delete this note?") && onDelete(n.id)}>Delete</button>
                  </span>
                </div>
              </>
            )}
          </div>
        ))}
      </div>
      {notes.length > 0 && <button className="ghost" onClick={download}>⬇ Download notes (.md)</button>}
    </div>
  );
}
