import { useEffect, useState } from "react";
import { api } from "../api/client";
import { t } from "../i18n";

const STAGES = [["uploaded", "Uploaded"], ["ocr_processed", "OCR processed"], ["patient_reviewed", "Patient reviewed"], ["patient_confirmed", "Patient confirmed"], ["doctor_verified", "Doctor verified"]];

// Five separate states. "Patient confirmed" is never shown as clinical verification.
export function StatusChips({ status }) {
  if (!status) return null;
  return (
    <div aria-label="Document status">
      {STAGES.map(([key, label]) => {
        const s = status[key] || {};
        const cls = s.failed ? "bad" : s.done ? "ok" : "";
        return <span key={key} className={`badge ${cls}`} title={s.at || ""}>{s.failed ? "✕" : s.done ? "✓" : "○"} {label}</span>;
      })}
    </div>
  );
}

function Question({ q, patientId, documentId, language, onChange }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = `/api/v1/patients/${encodeURIComponent(patientId)}/documents/${encodeURIComponent(documentId)}/followups/${encodeURIComponent(q.id)}`;
  async function send(body) {
    setBusy(true); setError("");
    try { onChange(await api(`${base}/answer`, { method: "POST", body })); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function skip() {
    setBusy(true); setError("");
    try { onChange(await api(`${base}/skip`, { method: "POST" })); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  return (
    <div className="question-box">
      <p><b>{q.question}</b></p>
      {q.answer_kind === "choice" ? (
        <div className="question-actions">
          {q.options.filter((o) => ["yes", "no"].includes(o.value)).map((o) => <button key={o.value} className="btn secondary" disabled={busy} onClick={() => send({ answer: o.value })}>{o.label}</button>)}
        </div>
      ) : (
        <div className="question-actions">
          <input aria-label={q.question} value={text} onChange={(e) => setText(e.target.value)} style={{ flex: 1, minWidth: 160 }} />
          <button className="btn" disabled={busy || !text.trim()} onClick={() => send({ answer: text.trim() })}>{t(language, "save")}</button>
        </div>
      )}
      <div className="question-actions">
        {q.options.filter((o) => ["unknown", "ask_doctor"].includes(o.value)).map((o) => <button key={o.value} className="btn secondary" disabled={busy} onClick={() => send({ unknown: o.value })}>{o.label}</button>)}
        <button className="btn secondary" disabled={busy} onClick={skip}>{t(language, "skip")}</button>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
    </div>
  );
}

function ExtractedFields({ record }) {
  const e = record.extraction;
  const corrections = record.patient_corrections || {};
  const shown = (path, f) => {
    if (corrections[path]) return <>{corrections[path].value} <span className="badge info">your correction</span></>;
    if (!f || f.value == null) return <span className="muted">{f?.status === "uncertain" ? "unreadable" : "not found"}</span>;
    return <>{f.value} {f.status === "uncertain" && <span className="badge warn">uncertain</span>}</>;
  };
  return (
    <div>
      <p className="muted small">Read automatically from your document (OCR). These values are unverified.</p>
      {e.report_date?.value && <div>Report date: {shown("report_date", e.report_date)}</div>}
      {e.facility?.value && <div>Facility: {e.facility.value}</div>}
      {e.clinical?.diagnosis?.value && <div>Diagnosis printed: {e.clinical.diagnosis.value}</div>}
      {e.medications?.map((m, i) => (
        <div key={i}>💊 {m.name.value} — strength: {shown(`medications[${i}].strength`, m.strength)}; frequency: {shown(`medications[${i}].frequency`, m.frequency)}; duration: {shown(`medications[${i}].duration`, m.duration)}</div>
      ))}
      {e.lab_results?.map((l, i) => (
        <div key={i}>🧪 {l.test.value}: {shown(`lab_results[${i}].result`, l.result)} {l.unit.value || ""} {l.reference_range.value ? `(reference ${l.reference_range.value})` : ""} {l.report_flag.value ? <span className="badge warn">report marks {l.report_flag.value}</span> : null}</div>
      ))}
      {!e.medications?.length && !e.lab_results?.length && !e.clinical?.diagnosis?.value && <p className="muted">No structured items were found. Review the text above.</p>}
    </div>
  );
}

// Targeted follow-up questions generated from what the OCR could not read or what conflicts.
export default function DocumentInsights({ patientId, document, language, refreshKey }) {
  const [record, setRecord] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;

    async function fetchRecord() {
      try {
        let rec = await api(`/api/v1/patients/${encodeURIComponent(patientId)}/documents/${encodeURIComponent(document.document_id)}/extraction`);
        const wantsNonEnglish = language === "Hindi" || language === "Marathi";
        const isDevanagari = (text) => /[\u0900-\u097F]/.test(text);
        if (rec.followups[0] && wantsNonEnglish !== isDevanagari(rec.followups[0].question)) {
          rec = await api(`/api/v1/patients/${encodeURIComponent(patientId)}/documents/${encodeURIComponent(document.document_id)}/followups/refresh`, { method: "POST", body: { language: language || "English" } });
        }
        if (active) {
          setRecord(rec);
          setError("");
        }
      } catch (e) {
        if (active) {
          setRecord(null);
          setError(e.status === 404 ? "" : e.message);
        }
      }
    }

    fetchRecord();
    return () => { active = false; };
  }, [patientId, document.document_id, language, refreshKey]);

  if (document.ocr_status !== "completed") return null;
  if (error) return <div className="notice error" role="alert">{error}</div>;
  if (!record) return null;
  const answers = Object.entries(record.followup_answers || {});
  return (
    <div style={{ marginTop: 10 }}>
      <h4>What we read from this document</h4>
      <ExtractedFields record={record} />
      {record.open_followups.length > 0 ? (
        <>
          <h4>A few things to check ({record.open_followups.length})</h4>
          <p className="muted small">We only ask about information that could not be read clearly. You can skip any question.</p>
          {record.open_followups.map((q) => <Question key={q.id} q={q} patientId={patientId} documentId={document.document_id} language={language} onChange={setRecord} />)}
        </>
      ) : record.followups.length > 0 ? <div className="notice success">All questions for this document are answered or skipped.</div> : <p className="muted">Nothing needs clarification.</p>}
      {answers.length > 0 && (
        <details><summary>Your answers ({answers.length})</summary>
          <ul>{answers.map(([id, a]) => <li key={id}>{id}: {a.unknown ? (a.unknown === "ask_doctor" ? "Please confirm with my doctor" : "I don't know / skipped") : a.value} <span className="badge info">provided by you</span></li>)}</ul></details>
      )}
    </div>
  );
}
