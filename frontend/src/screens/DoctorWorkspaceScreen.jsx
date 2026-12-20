import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import OpdReportView, { Prov } from "../components/OpdReportView";
import { FlagList } from "../components/EmergencyBanner";
import { FamilyHistoryView, PersonalHistoryView } from "../components/ProfileView";

const ACCESS_CATEGORIES = [["medical_history", "Past medical history"], ["surgery_history", "Previous surgeries"], ["family_history", "Family history"], ["personal_history", "Personal history (lifestyle)"], ["medications", "Medications"], ["allergies", "Allergies"], ["documents", "Documents"], ["previous_visits", "Previous consultations"]];
const ASSESSMENT_FIELDS = [["clinical_observations", "Clinical observations"], ["assessment", "Assessment"], ["suspected_conditions", "Suspected conditions"], ["recommended_investigations", "Recommended investigations"], ["treatment_plan", "Treatment plan"], ["prescribed_medication", "Prescribed medication"], ["follow_up_advice", "Follow-up advice"]];
const STATUS_BADGE = { waiting: "warn", in_review: "info", reviewed: "ok" };

function Queue({ cases, requests, open }) {
  const count = (s) => cases.filter((c) => c.status === s).length;
  const pendingReq = requests.filter((r) => r.status === "pending");
  return (
    <>
      <div className="stat-grid">
        <div className="stat"><b>{count("waiting")}</b><span>New cases</span></div>
        <div className="stat"><b>{count("in_review")}</b><span>In review</span></div>
        <div className="stat"><b>{count("reviewed")}</b><span>Reviewed</span></div>
        <div className="stat"><b>{pendingReq.length}</b><span>Pending history-access requests</span></div>
        <div className="stat"><b>{cases.filter((c) => c.unreviewed_flag_count > 0).length}</b><span>Cases with unreviewed flags</span></div>
      </div>
      <div className="panel" style={{ marginTop: 16 }}>
        <h3>Assigned OPD cases</h3>
        {cases.length === 0 ? <div className="empty">No cases have been submitted to you yet.</div> : (
          <table className="data-table"><thead><tr><th>Submitted</th><th>Patient</th><th>Complaint</th><th>Flags</th><th>Status</th><th /></tr></thead>
            <tbody>{cases.map((c) => (
              <tr key={c.visit_id}><td>{new Date(c.submitted_at).toLocaleString()}</td><td>{c.patient?.name || c.patient_id}</td><td>{c.main_complaint || "—"}</td>
                <td>{c.highest_flag ? <span className={`sev sev-${c.highest_flag}`}>{c.highest_flag}</span> : "—"} {c.unreviewed_flag_count > 0 && <span className="muted small">{c.unreviewed_flag_count} unreviewed</span>}</td>
                <td><span className={`badge ${STATUS_BADGE[c.status] || ""}`}>{c.status.replace("_", " ")}</span></td>
                <td><button className="btn" onClick={() => open(c.visit_id)}>Open case</button></td></tr>
            ))}</tbody></table>
        )}
      </div>
      <div className="panel"><h3>My historical-access requests</h3>
        {requests.length === 0 ? <div className="empty">You have not requested historical records.</div> : (
          <table className="data-table"><thead><tr><th>Requested</th><th>Categories</th><th>Status</th><th>Expires</th></tr></thead>
            <tbody>{requests.map((r) => <tr key={r.request_id}><td>{new Date(r.requested_at).toLocaleString()}</td><td>{r.categories.join(", ")}</td><td><span className={`badge ${r.status === "approved" ? "ok" : r.status === "pending" ? "warn" : "bad"}`}>{r.status}</span></td><td>{r.status === "approved" && r.expires_at ? new Date(r.expires_at).toLocaleTimeString() : "—"}</td></tr>)}</tbody></table>
        )}
      </div>
    </>
  );
}

function Case({ visitId, back, refreshList }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [history, setHistory] = useState(null);
  const [cats, setCats] = useState([]);
  const [reason, setReason] = useState("");
  const [assessment, setAssessment] = useState({});
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const d = await api(`/api/v1/opd/doctor/cases/${encodeURIComponent(visitId)}`);
      setData(d);
      setAssessment((cur) => (Object.keys(cur).length ? cur : (d.assessment || {})));
      if (d.granted_categories?.length) {
        try { setHistory(await api(`/api/v1/patients/${encodeURIComponent(d.patient_id)}/history-summary?visit_id=${encodeURIComponent(visitId)}`)); }
        catch { setHistory(null); }
      } else setHistory(null);
    } catch (e) { setError(e.message); }
  }, [visitId]);
  useEffect(() => {
    let active = true;
    async function fetchCase() {
      try {
        const result = await api(`/api/v1/opd/doctor/cases/${encodeURIComponent(visitId)}`);
        let historyResult = null;
        if (result.granted_categories?.length) {
          try {
            historyResult = await api(`/api/v1/patients/${encodeURIComponent(result.patient_id)}/history-summary?visit_id=${encodeURIComponent(visitId)}`);
          } catch {
            historyResult = null;
          }
        }
        if (active) {
          setData(result);
          setAssessment((current) => (Object.keys(current).length ? current : (result.assessment || {})));
          setHistory(historyResult);
        }
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    fetchCase();
    return () => { active = false; };
  }, [visitId]);

  const run = async (fn, okMessage) => {
    setBusy(true); setError(""); setInfo("");
    try { await fn(); if (okMessage) setInfo(okMessage); await load(); refreshList(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  if (!data) return <div className="portal-body">{error ? <div className="notice error">{error}</div> : <div className="empty">Loading case…</div>}<button className="btn secondary" onClick={back}>← Queue</button></div>;
  const report = data.report;
  const req = data.historical_access;
  const docs = report.document_findings || [];

  return (
    <div className="portal-body">
      <button className="btn secondary" onClick={back}>← Back to queue</button>
      <h2>Case for {report.patient?.name || data.patient_id} <span className={`badge ${STATUS_BADGE[data.status] || ""}`}>{data.status.replace("_", " ")}</span></h2>
      <div className="notice"><b>Section A - Current consultation</b> (this visit only, patient-reported today). <b>Section B - Saved historical information</b> appears below only for what the patient shared or approved. Background is never a symptom of this visit.</div>
      <h2 className="muted" style={{ fontSize: "1.05rem" }}>A. Current consultation</h2>
      {error && <div className="notice error" role="alert">{error}</div>}
      {info && <div className="notice success" role="status">{info}</div>}

      <div className="panel"><h3>Risk flags</h3>
        <FlagList flags={data.risk_flags} />
        {data.risk_flags.filter((f) => !f.reviewed_by_doctor).map((f) => (
          <div key={f.flag_id} className="question-actions"><span className="small">{f.title}</span>
            <button className="btn secondary" disabled={busy} onClick={() => run(() => api(`/api/v1/opd/doctor/cases/${encodeURIComponent(visitId)}/flags/${encodeURIComponent(f.flag_id)}/review`, { method: "PATCH", body: { note: "Acknowledged" } }), "Flag marked as reviewed.")}>Mark reviewed</button></div>
        ))}
      </div>

      <OpdReportView report={report} />

      <div className="panel"><h3>Shared document status</h3>
        {docs.length === 0 ? <p className="muted">No documents shared.</p> : docs.map((d) => {
          const s = d.status || {};
          return (
            <div key={d.document_id} className="question-box"><b>{d.file_name}</b>
              <div>{[["uploaded", "Uploaded"], ["ocr_processed", "OCR processed"], ["patient_reviewed", "Patient reviewed"], ["patient_confirmed", "Patient confirmed"], ["doctor_verified", "Doctor verified"]].map(([k, l]) => <span key={k} className={`badge ${s[k]?.done ? "ok" : ""}`}>{s[k]?.done ? "✓" : "○"} {l}</span>)}</div>
              <textarea aria-label="Verification notes" placeholder="Verification notes (optional)" value={notes[d.document_id] || ""} onChange={(e) => setNotes({ ...notes, [d.document_id]: e.target.value })} />
              <div className="question-actions">
                {!s.doctor_verified?.done
                  ? <button className="btn ok" disabled={busy} onClick={() => run(() => api(`/api/v1/patients/${encodeURIComponent(data.patient_id)}/documents/${encodeURIComponent(d.document_id)}/verification`, { method: "PATCH", body: { visit_id: visitId, verified: true, notes: notes[d.document_id] || null } }), "Document verified.")}>Verify document</button>
                  : <button className="btn secondary" disabled={busy} onClick={() => run(() => api(`/api/v1/patients/${encodeURIComponent(data.patient_id)}/documents/${encodeURIComponent(d.document_id)}/verification`, { method: "PATCH", body: { visit_id: visitId, verified: false } }), "Verification withdrawn.")}>Withdraw verification</button>}
              </div>
              <p className="muted small">Verification applies to the patient-confirmed text. Patient confirmation alone is not clinical verification.</p>
            </div>
          );
        })}
      </div>

      <h2 className="muted" style={{ fontSize: "1.05rem" }}>B. Saved historical information <span className="prov origin-saved_profile">Saved profile</span></h2>
      <div className="panel"><h3>Historical records (requires patient approval)</h3>
        {req && <p>Latest request: <span className={`badge ${req.status === "approved" ? "ok" : req.status === "pending" ? "warn" : "bad"}`}>{req.status}</span> {req.status === "approved" && req.expires_at && <span className="muted">expires {new Date(req.expires_at).toLocaleTimeString()}</span>}</p>}
        {history ? (
          <div>
            <p><Prov source="patient_reported" /> Approved categories: {history.granted_categories.join(", ")}</p>
            {history.family_history && <div><h4>family history</h4><FamilyHistoryView family={history.family_history} /></div>}
            {history.personal_history && <div><h4>personal history</h4><PersonalHistoryView personal={history.personal_history} /></div>}
            {["medical_history", "surgery_history", "medications", "allergies"].filter((k) => history[k]).map((k) => (
              <div key={k}><h4>{k.replace(/_/g, " ")}</h4>{history[k].length ? <ul>{history[k].map((e) => <li key={e.id || e.text}>{e.text} <span className="muted small">({new Date(e.recorded_at).toLocaleDateString()})</span></li>)}</ul> : <p className="muted">None recorded.</p>}</div>
            ))}
            {history.documents && <div><h4>documents</h4>{history.documents.map((d) => <div key={d.document_id}>{d.file_name} {d.patient_confirmed ? <Prov source="patient_confirmed" /> : <span className="badge">not confirmed by patient</span>}{d.verified && <Prov source="doctor_verified" />}</div>)}</div>}
            {history.previous_visits && <div><h4>previous consultations</h4>{history.previous_visits.length ? history.previous_visits.map((v) => <div key={v.visit_id}>{new Date(v.date).toLocaleDateString()} — {v.chief_complaint || "n/a"}</div>) : <p className="muted">None.</p>}</div>}
          </div>
        ) : (!req || ["declined", "expired", "withdrawn"].includes(req.status)) ? (
          <div>
            <p className="muted">Ask the patient to share more history. State why you need it and which categories.</p>
            <div className="field-row">{ACCESS_CATEGORIES.map(([k, l]) => <label className="chk" key={k}><input type="checkbox" checked={cats.includes(k)} onChange={() => setCats(cats.includes(k) ? cats.filter((c) => c !== k) : [...cats, k])} />{l}</label>)}</div>
            <textarea aria-label="Reason for access" placeholder="Reason (shown to the patient)" value={reason} onChange={(e) => setReason(e.target.value)} />
            <button className="btn" disabled={busy || !cats.length || reason.trim().length < 3} onClick={() => run(() => api("/api/v1/access-requests", { method: "POST", body: { visit_id: visitId, reason, categories: cats } }), "Request sent. You will see the records only if the patient approves.")}>Request access</button>
          </div>
        ) : <p className="muted">Waiting for the patient's decision.</p>}
      </div>

      <div className="panel"><h3>Doctor assessment <Prov source="doctor_verified" /></h3>
        <p className="muted small">Doctor-authored. Stored on this consultation only; never merged into the patient's history or the OCR data.</p>
        {ASSESSMENT_FIELDS.map(([k, l]) => <div key={k}><label htmlFor={`as-${k}`}>{l}</label><textarea id={`as-${k}`} value={assessment[k] || ""} onChange={(e) => setAssessment({ ...assessment, [k]: e.target.value })} /></div>)}
        <div className="question-actions">
          <button className="btn" disabled={busy} onClick={() => run(() => api(`/api/v1/opd/doctor/cases/${encodeURIComponent(visitId)}/assessment`, { method: "POST", body: Object.fromEntries(ASSESSMENT_FIELDS.map(([k]) => [k, assessment[k] || null])) }), "Assessment saved.")}>Save assessment</button>
          {data.status === "waiting" && <button className="btn secondary" disabled={busy} onClick={() => run(() => api(`/api/v1/opd/doctor/cases/${encodeURIComponent(visitId)}/status`, { method: "PATCH", body: { status: "in_review" } }), "Marked in review.")}>Start review</button>}
          {data.status !== "reviewed" && <button className="btn ok" disabled={busy} onClick={() => run(() => api(`/api/v1/opd/doctor/cases/${encodeURIComponent(visitId)}/status`, { method: "PATCH", body: { status: "reviewed" } }), "Case marked as reviewed.")}>Mark case reviewed</button>}
        </div>
      </div>
    </div>
  );
}

export default function DoctorWorkspaceScreen({ doctorUser, logout }) {
  const [cases, setCases] = useState([]);
  const [requests, setRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [openId, setOpenId] = useState("");

  const load = useCallback(async () => {
    try {
      const [c, r] = await Promise.all([api("/api/v1/opd/doctor/cases"), api("/api/v1/access-requests")]);
      setCases(c.cases); setRequests(r.requests); setError("");
    } catch (e) { setError(e.message); } finally { setLoading(false); }
  }, []);
  useEffect(() => {
    let active = true;
    async function fetchQueue() {
      try {
        const [caseResult, requestResult] = await Promise.all([
          api("/api/v1/opd/doctor/cases"),
          api("/api/v1/access-requests"),
        ]);
        if (active) {
          setCases(caseResult.cases);
          setRequests(requestResult.requests);
          setError("");
        }
      } catch (e) {
        if (active) setError(e.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    fetchQueue();
    return () => { active = false; };
  }, []);

  return (
    <div className="portal-shell">
      <div className="portal-top doctor"><strong>MediKiosk · Doctor Portal</strong>
        <span className="who">Dr. account {doctorUser?.doctorId} (demo sign-in) <button className="btn secondary" onClick={load} style={{ marginLeft: 8 }}>Refresh</button> <button className="btn secondary" onClick={logout}>Sign out</button></span></div>
      {openId ? <Case visitId={openId} back={() => setOpenId("")} refreshList={load} /> : (
        <div className="portal-body">
          {error && <div className="notice error" role="alert">{error}</div>}
          {loading ? <div className="empty">Loading your queue…</div> : <Queue cases={cases} requests={requests} open={setOpenId} />}
        </div>
      )}
    </div>
  );
}
