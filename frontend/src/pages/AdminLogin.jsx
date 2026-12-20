import { useState } from "react";
import { demoLogin } from "../api/client";

export default function AdminLogin({ onLogin, onBack }) {
  const [adminId, setAdminId] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const identity = await demoLogin("admin", adminId.trim(), pin);
      onLogin(identity);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="portal-shell">
      <div className="portal-top admin"><strong>MediKiosk · Administrative Portal</strong><span className="who">Demonstration sign-in</span></div>
      <div className="portal-body" style={{ maxWidth: 480 }}>
        <form className="panel" onSubmit={submit}>
          <h2>Administrator sign-in</h2>
          <p className="muted">Administrators manage accounts and monitor the system. They cannot see patient medical records.</p>
          <label htmlFor="admin-id">Administrator ID</label>
          <input id="admin-id" value={adminId} onChange={(e) => setAdminId(e.target.value)} placeholder="ADM-001" autoComplete="username" />
          <label htmlFor="admin-pin" style={{ marginTop: 10, display: "block" }}>Demo PIN</label>
          <input id="admin-pin" type="password" value={pin} onChange={(e) => setPin(e.target.value)} autoComplete="current-password" />
          <div className="notice">Demonstration authentication only. This is not real identity verification.</div>
          {error && <div className="notice error" role="alert">{error}</div>}
          <button className="btn" disabled={busy || !adminId.trim()}>{busy ? "Signing in…" : "Sign in"}</button>{" "}
          <button type="button" className="btn secondary" onClick={onBack}>← Back</button>
        </form>
      </div>
    </div>
  );
}
