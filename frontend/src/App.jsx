import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { api, getToken, setToken } from "./api.js";
import Logo from "./Logo.jsx";
import AuthPage from "./pages/AuthPage.jsx";
import Home from "./pages/Home.jsx";
import NotesPage from "./pages/NotesPage.jsx";
import VideoPage from "./pages/VideoPage.jsx";

export default function App() {
  const [authed, setAuthed] = useState(!!getToken());
  const [name, setName] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    const expired = () => setAuthed(false);
    window.addEventListener("auth-expired", expired);
    return () => window.removeEventListener("auth-expired", expired);
  }, []);

  useEffect(() => {
    if (authed) api.me().then((u) => setName(u.name || u.email.split("@")[0])).catch(() => {});
  }, [authed]);

  const logout = () => {
    setToken(null);
    setAuthed(false);
    setName("");
    navigate("/login");
  };

  if (!authed) {
    return (
      <Routes>
        <Route path="/login" element={<AuthPage onAuth={() => setAuthed(true)} />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  return (
    <>
      <header className="nav">
        <Link to="/" className="brand"><Logo /></Link>
        <nav className="row">
          <NavLink to="/" end className="navlink">Videos</NavLink>
          <NavLink to="/notes" className="navlink">My Notes</NavLink>
          {name && <span className="hello">Hi, {name.split(" ")[0]}</span>}
          <button className="ghost" onClick={logout}>Logout</button>
        </nav>
      </header>
      <main className="container">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/notes" element={<NotesPage />} />
          <Route path="/video/:id" element={<VideoPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}
