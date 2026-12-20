import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { FlagList } from "./EmergencyBanner";

const KINDS = [["medical_history", "Medical history"], ["surgery_history", "Surgeries"], ["medications", "Medications"], ["allergies", "Allergies"]];
const CAT_LABEL = { medical_history: "Past medical history", surgery_history: "Surgeries", medications: "Medications", allergies: "Allergies", documents: "Documents", previous_visits: "Previous consultations" };

// Consent centre: requests from doctors (with reason + categories), approve/decline, withdraw, consent history.
export function ConsentCenter({ patientId }) {
  const [requests, setRequests] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const load = useCallback(async () => {
    try { setRequests((await api(`/api/v1/patients/${encodeURIComponent(patientId)}/access-requests`)).requests); setError(""); } catch (e) { setError(e.message); }
  }, [patientId]);
  useEffect(() => {
    let active = true;
    async function fetchRequests() {
      try {
        const result = await api(`/api/v1/patients/${encodeURIComponent(patientId)}/access-requests`);
        if (active) {
          setRequests(result.requests);
          setError("");
        }
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    fetchRequests();
    return () => { active = false; };
  }, [patientId]);
  async function act(id, kind, body) {
    setBusy(id); setError("");
    try {
      await api(`/api/v1/patients/${encodeURIComponent(patientId)}/access-requests/${encodeURIComponent(id)}${kind === "withdraw" ? "/withdraw" : ""}`, { method: kind === "withdraw" ? "POST" : "PATCH", body });
      await load();
    } catch (e) { setError(e.message); } finally { setBusy(""); }
  }
  const pending = (requests || []).filter((r) => r.status === "pending");
  const active = (requests || []).filter((r) => r.status === "approved");
  const history = (requests || []).filter((r) => !["pending", "approved"].includes(r.status));
  return (
    <div className="summary-box" id="consent-center">
      <h3>Doctor requests to see your history</h3>
      <p>A doctor only receives the consultation you submit. To see more, they must ask you here. You decide, and you can withdraw at any time.</p>
      {error && <div className="notice error" role="alert">{error}</div>}
      {requests === null ? <p>Loading…</p> : <>
        {pending.length === 0 && active.length === 0 && <div className="empty">No pending or active requests.</div>}
        {pending.map((r) => (
          <div key={r.request_id} className="question-box">
            <p><b>{r.doctor_name || r.doctor_id}</b> asks to see: <b>{r.categories.map((c) => CAT_LABEL[c] || c).join(", ")}</b></p>
            <p>Reason: {r.reason || "No reason given"}</p>
            <p className="muted small">If you approve, access lasts a limited time and then ends automatically.</p>
            <div className="question-actions">
              <button className="btn ok" disabled={busy === r.request_id} onClick={() => act(r.request_id, "decide", { decision: "approved" })}>Approve</button>
              <button className="btn secondary" disabled={busy === r.request_id} onClick={() => act(r.request_id, "decide", { decision: "declined" })}>Decline</button>
            </div>
          </div>
        ))}
        {active.map((r) => (
          <div key={r.request_id} className="question-box">
            <p><span className="badge ok">Access active</span> {r.doctor_name || r.doctor_id} can see: {r.categories.map((c) => CAT_LABEL[c] || c).join(", ")}</p>
            <p className="muted small">Ends automatically at {r.expires_at ? new Date(r.expires_at).toLocaleTimeString() : "—"}.</p>
            <button className="btn danger" disabled={busy === r.request_id} onClick={() => act(r.request_id, "withdraw")}>Withdraw access now</button>
          </div>
        ))}
        {history.length > 0 && <details><summary>Consent history ({history.length})</summary>
          <table className="data-table"><thead><tr><th>Requested</th><th>Doctor</th><th>Categories</th><th>Outcome</th></tr></thead>
            <tbody>{history.map((r) => <tr key={r.request_id}><td>{new Date(r.requested_at).toLocaleString()}</td><td>{r.doctor_name || r.doctor_id}</td><td>{r.categories.map((c) => CAT_LABEL[c] || c).join(", ")}</td><td>{r.status}{r.withdrawn_at ? ` (${new Date(r.withdrawn_at).toLocaleTimeString()})` : ""}</td></tr>)}</tbody></table></details>}
      </>}
      <button className="btn secondary" onClick={load} style={{ marginTop: 8 }}>Refresh</button>
    </div>
  );
}

// Risk alerts + consultations.
export function VisitsAndAlerts({ patientId, refreshKey }) {
  const [alerts, setAlerts] = useState(null);
  const [visits, setVisits] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    Promise.all([api("/api/v1/opd/risk-alerts"), api("/api/v1/opd/visits")])
      .then(([a, v]) => { if (alive) { setAlerts(a.alerts); setVisits(v.visits); } })
      .catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [patientId, refreshKey]);
  return (
    <>
      <div className="summary-box"><h3>Risk alerts</h3>
        <p className="muted small">Warning signs noticed in your answers or documents. They help your doctor pay attention; they are not a diagnosis.</p>
        {error && <div className="notice error" role="alert">{error}</div>}
        {alerts === null ? <p>Loading…</p> : alerts.length === 0 ? <div className="empty">No risk alerts.</div> : <FlagList flags={alerts} />}
      </div>
      <div className="summary-box"><h3>My OPD consultations</h3>
        {visits === null ? <p>Loading…</p> : visits.length === 0 ? <div className="empty">You have not started an Instant OPD consultation.</div> : (
          <table className="data-table"><thead><tr><th>Submitted</th><th>Doctor</th><th>Status</th></tr></thead>
            <tbody>{visits.map((v) => <tr key={v.visit_id}><td>{new Date(v.submitted_at).toLocaleString()}</td><td>{v.doctor_name || v.doctor_id}</td><td><span className={`badge ${v.status === "reviewed" ? "ok" : "warn"}`}>{v.status.replace("_", " ")}</span></td></tr>)}</tbody></table>
        )}
      </div>
    </>
  );
}

// Correct saved history entries: the earlier value is kept with its timestamp.
export function HistoryCorrections({ patientRecord, patientId, onChanged }) {
  const [editing, setEditing] = useState(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const previous = patientRecord?.previous_values || {};
  async function save(kind, id) {
    try {
      await api(`/api/v1/patients/${encodeURIComponent(patientId)}/history/${kind}/${id}`, { method: "PATCH", body: { text } });
      setEditing(null); setError(""); onChanged();
    } catch (e) { setError(e.message); }
  }
  const any = KINDS.some(([k]) => (patientRecord?.[k] || []).length);
  return (
    <div className="summary-box"><h3>Correct my saved history</h3>
      <p className="muted small">Corrections keep the earlier value and its date, so your medical history is never silently overwritten.</p>
      {error && <div className="notice error" role="alert">{error}</div>}
      {!any && <div className="empty">No saved history entries to correct.</div>}
      {KINDS.map(([kind, label]) => (patientRecord?.[kind] || []).length > 0 && (
        <div key={kind}><h4>{label}</h4>
          {patientRecord[kind].map((entry) => (
            <div key={entry.id} className="field-row">
              {editing === `${kind}:${entry.id}` ? (
                <><input aria-label={`Correct ${label}`} value={text} onChange={(e) => setText(e.target.value)} />
                  <span><button className="btn" onClick={() => save(kind, entry.id)} disabled={!text.trim()}>Save correction</button>{" "}<button className="btn secondary" onClick={() => setEditing(null)}>Cancel</button></span></>
              ) : (
                <><span>{entry.text} <span className="muted small">({new Date(entry.recorded_at).toLocaleDateString()})</span></span>
                  <span><button className="btn secondary" onClick={() => { setEditing(`${kind}:${entry.id}`); setText(entry.text); }}>Correct</button></span></>
              )}
            </div>
          ))}
          {(previous[kind] || []).length > 0 && <details><summary>Earlier values ({previous[kind].length})</summary><ul>{previous[kind].map((p) => <li key={p.id}>{p.text} <span className="muted small">recorded {new Date(p.recorded_at).toLocaleDateString()}, replaced {new Date(p.superseded_at).toLocaleDateString()}</span></li>)}</ul></details>}
        </div>
      ))}
    </div>
  );
}
