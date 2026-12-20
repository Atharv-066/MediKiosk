import { t } from "../i18n";

const LABEL = { emergency: "Emergency", urgent: "Urgent review", important: "Important", informational: "Information" };

// Shown as soon as a rule fires - it does not wait for the interview to finish.
export default function EmergencyBanner({ flags, language }) {
  const serious = (flags || []).filter((f) => f.severity === "emergency" || f.severity === "urgent");
  if (!serious.length) return null;
  return (
    <div className="emergency-banner" role="alert" aria-live="assertive">
      <strong>⚠️ {t(language, "emergencyTitle")}</strong>
      {serious.map((flag) => (
        <div key={`${flag.rule_id}-${flag.trigger}`} className="emergency-item">
          <div><span className={`sev sev-${flag.severity}`}>{LABEL[flag.severity]}</span> <b>{flag.title}</b></div>
          <div className="muted">{flag.trigger} · {flag.source === "patient_reported" ? "patient-reported" : flag.source}</div>
          <div>{flag.recommended_action}</div>
        </div>
      ))}
      <p className="muted small">This is a screening aid, not a diagnosis. It does not replace a doctor or emergency services.</p>
    </div>
  );
}

export function FlagList({ flags }) {
  if (!flags?.length) return <p className="muted">No risk flags raised.</p>;
  return (
    <div className="flag-cards">
      {flags.map((flag) => (
        <div key={flag.flag_id || `${flag.rule_id}-${flag.trigger}`} className={`flag-card flag-${flag.severity}`}>
          <div className="flag-head"><span className={`sev sev-${flag.severity}`}>{LABEL[flag.severity] || flag.severity}</span><b>{flag.title}</b></div>
          <div><span className="muted">Trigger:</span> {flag.trigger}</div>
          <div><span className="muted">Source:</span> {SOURCE[flag.source] || flag.source}</div>
          <div><span className="muted">Why:</span> {flag.explanation}</div>
          <div><span className="muted">Action:</span> {flag.recommended_action}</div>
          <div className="muted small">Raised {flag.raised_at ? new Date(flag.raised_at).toLocaleString() : "—"} · {flag.reviewed_by_doctor ? `Reviewed by ${flag.reviewed_by}` : "Not yet reviewed by a doctor"}</div>
          {flag.review_note && <div className="small">Doctor note: {flag.review_note}</div>}
        </div>
      ))}
    </div>
  );
}

const SOURCE = {
  patient_reported: "Patient-reported",
  ocr_extracted: "OCR-extracted (unconfirmed)",
  ocr_patient_confirmed: "OCR-extracted, patient-confirmed",
};
