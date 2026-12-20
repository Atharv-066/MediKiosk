import { useEffect, useState } from "react";
import { api } from "../api/client";
import { t } from "../i18n";
import OpdReportView from "../components/OpdReportView";

const STEPS = ["Introduction", "Doctor & sharing", "Review report", "Confirm", "Submitted"];
const CATEGORY_LABELS = { medications: "Current medications", allergies: "Allergies", medical_history: "Past medical history", surgery_history: "Previous surgeries", family_history: "Family history (from My Medical History)", personal_history: "Personal history (from My Medical History)" };

// Instant OPD portal: a consultation workspace that is separate from the patient's longitudinal history.
// Nothing is sent to a doctor until the final explicit confirmation.
export default function InstantOpdScreen({ patientUser, language, intakeId: initialIntakeId, setScreen, onSubmitted }) {
  const patientId = patientUser?.patientId;
  const [step, setStep] = useState(0);
  const [intakes, setIntakes] = useState(null);
  const [intakeId, setIntakeId] = useState(initialIntakeId || "");
  const [doctors, setDoctors] = useState([]);
  const [doctorId, setDoctorId] = useState("");
  const [record, setRecord] = useState(null);
  const [categories, setCategories] = useState(["medications", "allergies"]);
  const [documentIds, setDocumentIds] = useState([]);
  const [report, setReport] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    async function fetchInitialData() {
      try {
        const [list, docs, rec] = await Promise.all([
          api(`/api/v1/patients/${encodeURIComponent(patientId)}/history-intakes`),
          api("/api/v1/doctors"),
          api(`/api/v1/patients/${encodeURIComponent(patientId)}`).catch(() => null),
        ]);
        const pending = (list.history_intakes || []).filter(
          (item) => item.status === "history_completed"
        );
        if (active) {
          setIntakes(pending);
          setDoctors(docs.doctors || []);
          setDoctorId((current) => current || docs.doctors?.[0]?.id || "");
          setRecord(rec);
          setIntakeId((current) =>
            (current && pending.some((item) => item.intake_id === current))
              ? current
              : (pending[0]?.intake_id || "")
          );
        }
      } catch (e) {
        if (active) {
          setError(e.message);
          setIntakes([]);
        }
      }
    }
    fetchInitialData();
    return () => { active = false; };
  }, [patientId]);

  const shareableDocs = (record?.documents || []).filter((d) => d.ocr_status === "completed" && d.patient_confirmed);
  const toggle = (list, setList, value) => setList(list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);

  async function preview() {
    setBusy(true); setError("");
    try {
      const data = await api(`/api/v1/opd/${encodeURIComponent(intakeId)}/preview`, { method: "POST", body: { doctor_id: doctorId, categories, document_ids: documentIds } });
      setReport(data.report); setConfirmed(false); setStep(2);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function submit() {
    setBusy(true); setError("");
    try {
      const data = await api(`/api/v1/opd/${encodeURIComponent(intakeId)}/submit`, { method: "POST", body: { doctor_id: doctorId, confirmed: true, categories, document_ids: documentIds } });
      setResult(data); setStep(4); onSubmitted?.(intakeId);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  return (
    <div className="portal-shell">
      <div className="portal-top opd"><strong>MediKiosk · Instant OPD</strong><span className="who">Consultation workspace · patient {patientId}</span></div>
      <div className="portal-body">
        <ol className="steps" aria-label="Progress">{STEPS.map((label, i) => <li key={label} className={i === step ? "current" : i < step ? "done" : ""}>{i + 1}. {label}</li>)}</ol>
        {error && <div className="notice error" role="alert">{error}</div>}

        {step === 0 && (
          <div className="panel">
            <h2>You are starting a doctor consultation</h2>
            <p>Instant OPD prepares <b>one consultation about the problem you have now</b> for <b>one doctor</b>. It is separate from your saved health profile (My Medical History): only what you choose below is shared, and nothing is sent until you confirm at the end.</p>
            {intakes === null ? <div className="empty">Loading…</div> : intakes.length === 0 ? (
              <div className="notice">You have no consultation ready to send. Start Instant OPD from the Patient Portal and answer the questions about your current problem first.</div>
            ) : (
              <>
                <label htmlFor="opd-intake">Consultation to send</label>
                <select id="opd-intake" value={intakeId} onChange={(e) => setIntakeId(e.target.value)}>
                  {intakes.map((i) => <option key={i.intake_id} value={i.intake_id}>{i.chief_complaint || "No complaint"} — {new Date(i.completed_at).toLocaleString()}</option>)}
                </select>
                <p style={{ marginTop: 12 }}><button className="btn ok" onClick={() => setStep(1)} disabled={!intakeId}>Begin consultation workflow →</button></p>
              </>
            )}
            <button className="btn secondary" onClick={() => setScreen("patientPortal")}>← Back to Patient Portal</button>
          </div>
        )}

        {step === 1 && (
          <div className="panel">
            <h2>Choose the doctor and what to share</h2>
            <label htmlFor="opd-doctor">Doctor</label>
            <select id="opd-doctor" value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>{doctors.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.id})</option>)}</select>
            <p className="muted small">Demo doctors. Sign in to the Doctor Portal with this ID to see the case.</p>
            <h3>Information from your saved health profile</h3>
            <p className="muted small">Optional. Nothing here is shared unless you tick it. If you have not filled in a section, the doctor sees "Not provided", never "No". You can fill it in later under My Medical History.</p>
            {Object.entries(CATEGORY_LABELS).map(([key, label]) => (
              <label className="chk" key={key}><input type="checkbox" checked={categories.includes(key)} onChange={() => toggle(categories, setCategories, key)} />{label}</label>
            ))}
            <h3>Documents</h3>
            {shareableDocs.length === 0 ? <p className="muted">No documents are ready. Only documents whose text you have confirmed can be shared.</p> : shareableDocs.map((d) => (
              <label className="chk" key={d.document_id}><input type="checkbox" checked={documentIds.includes(d.document_id)} onChange={() => toggle(documentIds, setDocumentIds, d.document_id)} />{d.file_name} <span className="muted">({d.document_type})</span></label>
            ))}
            <p><button className="btn ok" onClick={preview} disabled={busy || !doctorId}>{busy ? "Preparing…" : "Preview my report →"}</button>{" "}
              <button className="btn secondary" onClick={() => setStep(0)}>← Back</button></p>
          </div>
        )}

        {step === 2 && report && (
          <>
            <div className="notice"><b>{t(language, "reviewBeforeShare")}.</b> Doctor: {report.doctor?.name}. Sharing: {report.sharing.categories.map((c) => CATEGORY_LABELS[c]).join(", ") || "no saved-history categories"}; {report.sharing.document_ids.length} document(s). This is a preview; nothing has been sent.</div>
            <OpdReportView report={report} />
            <div className="panel">
              <h3>Need to change something?</h3>
              <p className="muted">Your answers for this consultation are fixed once history-taking is complete. You can correct your saved profile entries and document details in the Patient Portal / My Medical History, or redo the consultation questions.</p>
              <button className="btn secondary" onClick={() => setScreen("patientPortal")}>Open Patient Portal to correct information</button>{" "}
              <button className="btn secondary" onClick={() => setScreen("consent")}>Redo the consultation questions</button>
            </div>
            <button className="btn ok" onClick={() => setStep(3)}>Continue to confirmation →</button>{" "}
            <button className="btn secondary" onClick={() => setStep(1)}>← Change sharing</button>
          </>
        )}

        {step === 3 && report && (
          <div className="panel">
            <h2>Confirm submission</h2>
            <p>You are about to send <b>this consultation only</b> to <b>{report.doctor?.name}</b>. The doctor will not receive your full medical history. If they need more, they must ask you and you can approve or decline.</p>
            {report.risk_flags?.some((f) => f.severity === "emergency") && <div className="notice error" role="alert">Your answers include a possible emergency warning. If you feel very unwell, tell the clinic staff now or call 112.</div>}
            <label className="chk"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />{t(language, "confirmShare")}</label>
            <button className="btn ok" onClick={submit} disabled={!confirmed || busy}>{busy ? "Submitting…" : t(language, "submit")}</button>{" "}
            <button className="btn secondary" onClick={() => setStep(2)} disabled={busy}>← Back to report</button>
          </div>
        )}

        {step === 4 && result && (
          <div className="panel">
            <div className="notice success" role="status"><b>Submitted successfully.</b> Your consultation report was added to the queue of {result.doctor.name}.</div>
            <p>Consultation ID: <code>{result.visit_id}</code></p>
            <p className="muted">Only this consultation was shared. If the doctor asks for more of your history, the request will appear in your Patient Portal.</p>
            <button className="btn" onClick={() => setScreen("patientPortal")}>{t(language, "returnPortal")}</button>
          </div>
        )}
      </div>
    </div>
  );
}
