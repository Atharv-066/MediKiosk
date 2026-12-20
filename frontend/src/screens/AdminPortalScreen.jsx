import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";

const TABS = [["overview", "Overview"], ["accounts", "Accounts"], ["requests", "Requests"], ["audit", "Audit & activity"]];
const AUDIT_CATEGORIES = [["", "All events"], ["login", "Logins"], ["documents", "Documents & OCR"], ["history", "History"], ["opd", "OPD"], ["access", "Access & consent"], ["admin", "Admin actions"]];

function Stat({ label, value, sub }) {
  return <div className="stat"><b>{value ?? "—"}</b><span>{label}</span>{sub && <div className="muted small">{sub}</div>}</div>;
}

function Overview({ stats }) {
  if (!stats) return <div className="empty">Loading…</div>;
  const ocr = stats.documents.ocr;
  return (
    <>
      <div className="stat-grid">
        <Stat label="Registered patients" value={stats.patients.total} sub={`${stats.patients.active} active`} />
        <Stat label="Registered doctors" value={stats.doctors.total} sub={`${stats.doctors.active} active`} />
        <Stat label="OPD consultations" value={stats.opd_consultations.total} />
        <Stat label="Completed history intakes" value={stats.history_intakes.completed_total} sub={`${stats.history_intakes.saved_not_submitted} not sent to a doctor`} />
        <Stat label="Uploaded documents" value={stats.documents.total} />
        <Stat label="OCR success" value={stats.documents.ocr_success_rate == null ? "—" : `${Math.round(stats.documents.ocr_success_rate * 100)}%`} sub={`${ocr.completed} ok · ${ocr.failed} failed`} />
        <Stat label="Pending admin requests" value={stats.pending_admin_requests} />
        <Stat label="Pending access requests" value={stats.access_requests.pending} />
        <Stat label="Failed logins (24h)" value={stats.activity.failed_logins_last_24h} />
        <Stat label="Events (24h)" value={stats.activity.events_last_24h} />
      </div>
      <div className="panel" style={{ marginTop: 16 }}>
        <h3>System activity (last 24 hours)</h3>
        {stats.activity.top_actions_last_24h.length === 0 ? <div className="empty">No recorded activity yet.</div> : (
          <table className="data-table"><thead><tr><th>Event</th><th>Count</th></tr></thead>
            <tbody>{stats.activity.top_actions_last_24h.map((row) => <tr key={row.action}><td>{row.action}</td><td>{row.count}</td></tr>)}</tbody></table>
        )}
      </div>
    </>
  );
}

function Accounts({ reload, setMessage }) {
  const [patients, setPatients] = useState(null);
  const [doctors, setDoctors] = useState(null);
  const [form, setForm] = useState({ doctor_id: "", name: "", specialty: "" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [p, d] = await Promise.all([api("/api/v1/admin/accounts/patients"), api("/api/v1/admin/accounts/doctors")]);
      setPatients(p.patients);
      setDoctors(d.doctors);
    } catch (e) { setMessage({ error: e.message }); }
  }, [setMessage]);
  useEffect(() => {
    let active = true;
    async function fetchAccounts() {
      try {
        const [patientsResult, doctorsResult] = await Promise.all([
          api("/api/v1/admin/accounts/patients"),
          api("/api/v1/admin/accounts/doctors"),
        ]);
        if (active) {
          setPatients(patientsResult.patients);
          setDoctors(doctorsResult.doctors);
        }
      } catch (e) {
        if (active) setMessage({ error: e.message });
      }
    }
    fetchAccounts();
    return () => { active = false; };
  }, [setMessage]);

  async function toggle(role, id, active) {
    if (!window.confirm(`${active ? "Activate" : "Deactivate"} ${role} account ${id}?`)) return;
    try {
      await api(`/api/v1/admin/accounts/${role}/${encodeURIComponent(id)}/status`, { method: "PATCH", body: { active } });
      setMessage({ ok: `${id} ${active ? "activated" : "deactivated"}.` });
      await load(); reload();
    } catch (e) { setMessage({ error: e.message }); }
  }
  async function register(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await api("/api/v1/admin/accounts/doctors", { method: "POST", body: { ...form, specialty: form.specialty || null } });
      setMessage({ ok: `Doctor ${form.doctor_id.toUpperCase()} registered.` });
      setForm({ doctor_id: "", name: "", specialty: "" });
      await load(); reload();
    } catch (e) { setMessage({ error: e.message }); } finally { setBusy(false); }
  }

  return (
    <>
      <div className="panel">
        <h3>Doctors</h3>
        {!doctors ? <div className="empty">Loading…</div> : (
          <table className="data-table"><thead><tr><th>ID</th><th>Name</th><th>Specialty</th><th>Created</th><th>Cases</th><th>Status</th><th /></tr></thead>
            <tbody>{doctors.map((d) => (
              <tr key={d.doctor_id}><td>{d.doctor_id}</td><td>{d.name}</td><td>{d.specialty || "—"}</td><td>{d.created_at ? new Date(d.created_at).toLocaleDateString() : "—"}</td><td>{d.assigned_case_count}</td>
                <td><span className={`badge ${d.active ? "ok" : "bad"}`}>{d.active ? "Active" : "Inactive"}</span></td>
                <td><button className="btn secondary" onClick={() => toggle("doctor", d.doctor_id, !d.active)}>{d.active ? "Deactivate" : "Activate"}</button></td></tr>
            ))}</tbody></table>
        )}
        <form onSubmit={register} style={{ marginTop: 14 }}>
          <h4>Register a demo doctor</h4>
          <div className="field-row">
            <input aria-label="Doctor ID" placeholder="Doctor ID (e.g. DOC-003)" value={form.doctor_id} onChange={(e) => setForm({ ...form, doctor_id: e.target.value })} />
            <input aria-label="Doctor name" placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            <input aria-label="Specialty" placeholder="Specialty (optional)" value={form.specialty} onChange={(e) => setForm({ ...form, specialty: e.target.value })} />
          </div>
          <button className="btn" disabled={busy || !form.doctor_id.trim() || !form.name.trim()}>Register doctor</button>
        </form>
      </div>
      <div className="panel">
        <h3>Patient accounts</h3>
        <p className="muted small">Account metadata only. Medical histories, documents and consultations are not shown to administrators.</p>
        {!patients ? <div className="empty">Loading…</div> : patients.length === 0 ? <div className="empty">No patient accounts yet.</div> : (
          <table className="data-table"><thead><tr><th>Patient ID</th><th>Created</th><th>Documents</th><th>History intakes</th><th>OPD visits</th><th>Status</th><th /></tr></thead>
            <tbody>{patients.map((p) => (
              <tr key={p.patient_id}><td>{p.patient_id}</td><td>{p.created_at ? new Date(p.created_at).toLocaleDateString() : "—"}</td><td>{p.document_count}</td><td>{p.history_intake_count}</td><td>{p.opd_visit_count}</td>
                <td><span className={`badge ${p.active ? "ok" : "bad"}`}>{p.active ? "Active" : "Inactive"}</span></td>
                <td><button className="btn secondary" onClick={() => toggle("patient", p.patient_id, !p.active)}>{p.active ? "Deactivate" : "Activate"}</button></td></tr>
            ))}</tbody></table>
        )}
      </div>
    </>
  );
}

function Requests({ reload, setMessage }) {
  const [items, setItems] = useState(null);
  const load = useCallback(async () => {
    try { setItems((await api("/api/v1/admin/requests")).requests); } catch (e) { setMessage({ error: e.message }); }
  }, [setMessage]);
  useEffect(() => {
    let active = true;
    async function fetchRequests() {
      try {
        const result = await api("/api/v1/admin/requests");
        if (active) setItems(result.requests);
      } catch (e) {
        if (active) setMessage({ error: e.message });
      }
    }
    fetchRequests();
    return () => { active = false; };
  }, [setMessage]);
  async function decide(id, decision) {
    try {
      await api(`/api/v1/admin/requests/${encodeURIComponent(id)}`, { method: "PATCH", body: { decision } });
      setMessage({ ok: `Request ${decision}.` });
      await load(); reload();
    } catch (e) { setMessage({ error: e.message }); }
  }
  if (!items) return <div className="empty">Loading…</div>;
  if (!items.length) return <div className="empty">No account requests have been filed.</div>;
  return (
    <div className="panel"><h3>Account-related requests</h3>
      <table className="data-table"><thead><tr><th>Filed</th><th>Account</th><th>Type</th><th>Note</th><th>Status</th><th /></tr></thead>
        <tbody>{items.map((r) => (
          <tr key={r.request_id}><td>{new Date(r.created_at).toLocaleString()}</td><td>{r.account_role} · {r.account_id}</td><td>{r.request_type}</td><td>{r.note || "—"}</td>
            <td><span className={`badge ${r.status === "pending" ? "warn" : r.status === "approved" ? "ok" : "bad"}`}>{r.status}</span></td>
            <td>{r.status === "pending" && <><button className="btn ok" onClick={() => decide(r.request_id, "approved")}>Approve</button>{" "}<button className="btn secondary" onClick={() => decide(r.request_id, "declined")}>Decline</button></>}</td></tr>
        ))}</tbody></table>
    </div>
  );
}

function Audit({ setMessage }) {
  const [category, setCategory] = useState("");
  const [events, setEvents] = useState(null);
  useEffect(() => {
    let alive = true;
    api(`/api/v1/admin/audit-events?limit=150${category ? `&category=${category}` : ""}`)
      .then((d) => alive && setEvents(d.events)).catch((e) => setMessage({ error: e.message }));
    return () => { alive = false; };
  }, [category, setMessage]);
  return (
    <div className="panel"><h3>Audit trail</h3>
      <p className="muted small">Operational metadata only. Clinical content is filtered out on the server.</p>
      <select aria-label="Audit category" value={category} onChange={(e) => { setEvents(null); setCategory(e.target.value); }} style={{ maxWidth: 260 }}>
        {AUDIT_CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
      {!events ? <div className="empty">Loading…</div> : events.length === 0 ? <div className="empty">No events in this category.</div> : (
        <table className="data-table"><thead><tr><th>Time</th><th>Actor</th><th>Event</th><th>Resource</th><th>Details</th></tr></thead>
          <tbody>{events.map((e) => (
            <tr key={e.event_id}><td>{new Date(e.occurred_at).toLocaleString()}</td><td>{e.actor_role} · {e.actor_id}</td>
              <td><span className={`badge ${e.action === "login_failed" ? "bad" : "info"}`}>{e.action}</span></td><td>{e.resource_type}</td>
              <td className="small">{Object.entries(e.details || {}).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${k}: ${v}`).join(" · ") || "—"}</td></tr>
          ))}</tbody></table>
      )}
    </div>
  );
}

export default function AdminPortalScreen({ adminUser, logout }) {
  const [tab, setTab] = useState("overview");
  const [stats, setStats] = useState(null);
  const [message, setMessage] = useState(null);
  const loadStats = useCallback(async () => {
    try { setStats((await api("/api/v1/admin/dashboard")).stats); } catch (e) { setMessage({ error: e.message }); }
  }, []);
  useEffect(() => {
    let active = true;
    async function fetchStats() {
      try {
        const result = await api("/api/v1/admin/dashboard");
        if (active) setStats(result.stats);
      } catch (e) {
        if (active) setMessage({ error: e.message });
      }
    }
    fetchStats();
    return () => { active = false; };
  }, []);

  return (
    <div className="portal-shell">
      <div className="portal-top admin">
        <strong>MediKiosk · Administrative Portal</strong>
        <span className="who">Signed in as {adminUser?.subject} (demo) <button className="btn secondary" onClick={logout} style={{ marginLeft: 8 }}>Sign out</button></span>
      </div>
      <div className="portal-body">
        <div className="notice">Administrators manage the system, not patient treatment. Patient histories, consultation narratives, prescriptions and results are never displayed here.</div>
        <div className="tabs" role="tablist">{TABS.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => { setMessage(null); setTab(id); }}>{label}</button>)}</div>
        {message?.error && <div className="notice error" role="alert">{message.error}</div>}
        {message?.ok && <div className="notice success" role="status">{message.ok}</div>}
        {tab === "overview" && <Overview stats={stats} />}
        {tab === "accounts" && <Accounts reload={loadStats} setMessage={setMessage} />}
        {tab === "requests" && <Requests reload={loadStats} setMessage={setMessage} />}
        {tab === "audit" && <Audit setMessage={setMessage} />}
      </div>
    </div>
  );
}
