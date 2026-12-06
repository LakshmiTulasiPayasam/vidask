import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, setToken } from "../api.js";
import Logo from "../Logo.jsx";

const hasLetterAndNumber = (p) => /[A-Za-z]/.test(p) && /\d/.test(p);

function strength(p) {
  let score = 0;
  if (p.length >= 8) score++;
  if (p.length >= 12) score++;
  if (/[a-z]/.test(p) && /[A-Z]/.test(p)) score++;
  if (/\d/.test(p) && /[A-Za-z]/.test(p)) score++;
  if (/[^A-Za-z0-9]/.test(p)) score++;
  return Math.min(score, 4);
}
const LABELS = ["Too weak", "Weak", "Okay", "Good", "Strong"];

function PasswordField({ label, value, onChange, autoComplete, children }) {
  const [show, setShow] = useState(false);
  return (
    <label className="field">{label}
      <span className="pw">
        <input type={show ? "text" : "password"} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} required />
        <button type="button" className="eye" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}>
          {show ? "Hide" : "Show"}
        </button>
      </span>
      {children}
    </label>
  );
}

export default function AuthPage({ onAuth }) {
  const [mode, setMode] = useState("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const register = mode === "register";
  const score = strength(password);

  const validate = () => {
    if (!register) return "";
    if (name.trim().length < 2) return "Please enter your full name.";
    if (password.length < 8) return "Password must be at least 8 characters.";
    if (!hasLetterAndNumber(password)) return "Password needs at least one letter and one number.";
    if (password !== confirm) return "Passwords do not match.";
    return "";
  };

  const submit = async (e) => {
    e.preventDefault();
    const problem = validate();
    if (problem) return setError(problem);
    setError("");
    setBusy(true);
    try {
      const { access_token } = register
        ? await api.register(name.trim(), email.trim(), password, confirm)
        : await api.login(email.trim(), password);
      setToken(access_token);
      onAuth();
      navigate("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const switchMode = () => { setMode(register ? "login" : "register"); setError(""); setConfirm(""); };

  return (
    <div className="auth">
      <div className="auth-shell">
        <aside className="auth-side">
          <Logo />
          <h2>Learn from any YouTube video, faster.</h2>
          <ul>
            <li>Concept-wise summaries</li>
            <li>Ask questions by text or voice</li>
            <li>Keep your own notes per video</li>
          </ul>
        </aside>
        <form className="auth-form" onSubmit={submit} noValidate>
          <h1>{register ? "Create your account" : "Welcome back"}</h1>
          <p className="muted">{register ? "It only takes a minute." : "Login to continue."}</p>

          {register && (
            <label className="field">Full name
              <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required autoFocus />
            </label>
          )}
          <label className="field">Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required autoFocus={!register} />
          </label>
          <PasswordField label="Password" value={password} onChange={setPassword} autoComplete={register ? "new-password" : "current-password"}>
            {register && password && (
              <span className="strength" data-level={score}>
                <span className="bars"><i /><i /><i /><i /></span>
                <small>{LABELS[score]}</small>
              </span>
            )}
          </PasswordField>
          {register && <p className="hint">Use 8+ characters with letters and numbers.</p>}
          {register && (
            <PasswordField label="Confirm password" value={confirm} onChange={setConfirm} autoComplete="new-password">
              {confirm && <small className={password === confirm ? "ok" : "error"}>{password === confirm ? "Passwords match" : "Passwords do not match"}</small>}
            </PasswordField>
          )}

          {error && <p className="error" role="alert">{error}</p>}
          <button className="primary big" disabled={busy}>
            {busy ? "Please wait..." : register ? "Create account" : "Login"}
          </button>
          <button type="button" className="link" onClick={switchMode}>
            {register ? "Already have an account? Login" : "New here? Create an account"}
          </button>
        </form>
      </div>
    </div>
  );
}
