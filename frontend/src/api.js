const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
export const ERROR_MARK = "[[ERROR]]";

export const getToken = () => {
  try { return localStorage.getItem("token"); } catch { return null; }
};
export const setToken = (t) => {
  try { t ? localStorage.setItem("token", t) : localStorage.removeItem("token"); } catch { /* ignore */ }
};

const headers = () => {
  const h = { "Content-Type": "application/json" };
  const token = getToken();
  if (token) h.Authorization = `Bearer ${token}`;
  return h;
};

async function fail(res) {
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && getToken()) {
    setToken(null);
    window.dispatchEvent(new Event("auth-expired"));
  }
  const d = data.detail;
  const clean = (m) => String(m).replace(/^Value error, /, "");
  throw new Error(
    typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => clean(x.msg)).join(", ") : "Request failed"
  );
}

async function fetchApi(path, options = {}) {
  try {
    return await fetch(BASE + path, { ...options, headers: headers() });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error("Cannot reach the server. Is the backend running?");
  }
}

async function request(path, options = {}) {
  const res = await fetchApi(path, options);
  if (res.status === 204) return null;
  if (!res.ok) await fail(res);
  return res.json();
}

const send = (method) => (path, body) => request(path, { method, body: JSON.stringify(body) });
const post = send("POST");
const put = send("PUT");
const del = (path) => request(path, { method: "DELETE" });

export const api = {
  register: (name, email, password, confirm_password) =>
    post("/auth/register", { name, email, password, confirm_password }),
  login: (email, password) => post("/auth/login", { email, password }),
  me: () => request("/auth/me"),

  addVideo: (url, language) => post("/videos", { url, language }),
  videos: () => request("/videos"),
  video: (id) => request(`/videos/${id}`),
  removeVideo: (id) => del(`/videos/${id}`),

  chats: (id) => request(`/videos/${id}/chats`),
  clearChats: (id) => del(`/videos/${id}/chats`),

  notes: (id) => request(`/videos/${id}/notes`),
  addNote: (id, content) => post(`/videos/${id}/notes`, { content }),
  editNote: (id, nid, content) => put(`/videos/${id}/notes/${nid}`, { content }),
  removeNote: (id, nid) => del(`/videos/${id}/notes/${nid}`),
  allNotes: () => request("/notes"),

  // Streams the answer; onText receives the full text so far.
  async askStream(id, question, voice, signal, onText) {
    const res = await fetchApi(`/videos/${id}/ask`, {
      method: "POST", body: JSON.stringify({ question, voice }), signal,
    });
    if (!res.ok) await fail(res);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let full = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      full += dec.decode(value, { stream: true });
      onText(full.split(ERROR_MARK)[0]);
    }
    const [text, err] = full.split(ERROR_MARK);
    if (err) throw new Error(err.trim());
    return text;
  },

  // Returns an object URL for an mp3 of the text
  async tts(text, lang, signal) {
    const res = await fetchApi("/tts", { method: "POST", body: JSON.stringify({ text, lang }), signal });
    if (!res.ok) await fail(res);
    return URL.createObjectURL(await res.blob());
  },
};
