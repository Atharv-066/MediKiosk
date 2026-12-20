import { FlagList } from "./EmergencyBanner";
import { FamilyHistoryView, PersonalHistoryView } from "./ProfileView";

const PROV_LABEL = {
  patient_reported: "Patient-reported",
  ocr_extracted: "OCR-extracted (unverified)",
  patient_confirmed: "Patient-confirmed",
  doctor_verified: "Doctor-verified",
};

const ORIGIN_LABEL = { current_consultation: "Current consultation", saved_profile: "Saved profile" };

// Separates what was said about TODAY's problem from background saved in the patient's profile.
export function Origin({ origin }) {
  if (!origin) return null;
  return <span className={`prov origin-${origin}`}>{ORIGIN_LABEL[origin] || origin}</span>;
}

export function Prov({ source }) {
  if (!source) return null;
  return <span className={`prov prov-${source}`}>{PROV_LABEL[source] || source}</span>;
}

function fieldText(f) {
  if (!f) return "—";
  if (f.value) return f.value;
  return f.status === "uncertain" ? "unreadable" : "not stated";
}

function Entries({ items, empty }) {
  if (!items?.length) return <p className="muted">{empty}</p>;
  return <ul>{items.map((e, i) => <li key={i}>{e.text}<Origin origin={e.origin} /><Prov source={e.provenance} /></li>)}</ul>;
}

function Finding({ finding }) {
  return (
    <div className="question-box">
      <b>{finding.file_name}</b> <span className="muted">({finding.document_type})</span><Prov source={finding.provenance} />
      {finding.items.length === 0 && <p className="muted">No structured items were extracted.</p>}
      {finding.items.map((item, i) => {
        const f = item.fields;
        if (item.kind === "medication") {
          return <div key={i}>💊 {fieldText(f.name)} — {fieldText(f.strength)}, {fieldText(f.frequency)}, duration: {fieldText(f.duration)}
            {["strength", "frequency", "duration"].some((k) => f[k].source === "patient_reported") && <Prov source="patient_reported" />}
            {f.name.source === "ocr_extracted" && <Prov source="ocr_extracted" />}</div>;
        }
        if (item.kind === "lab_result") {
          return <div key={i}>🧪 {fieldText(f.test)}: {fieldText(f.result)} {f.unit.value || ""} {f.reference_range.value ? `(ref ${f.reference_range.value})` : ""} {f.report_flag.value ? `[report marks ${f.report_flag.value}]` : ""}
            <Prov source={f.result.source} /></div>;
        }
        return <div key={i}>Diagnosis printed in document: {fieldText(f.diagnosis)}<Prov source={f.diagnosis.source} /></div>;
      })}
    </div>
  );
}

// Used by the patient (review before sharing) and by the doctor (what was shared).
export default function OpdReportView({ report }) {
  if (!report) return null;
  const p = report.patient || {};
  return (
    <div className="opd-report">
      <div className="panel"><h3>1–3. Patient and consultation</h3>
        <div><b>{p.name || "Name not provided"}</b> · {p.age ?? "age n/a"} · {p.sex || "sex n/a"} · ID {p.patient_id} <Prov source={p.provenance} /></div>
        <div>Consultation ID: <code>{report.consultation_id}</code></div>
        <div>Date/time: {report.date_time ? new Date(report.date_time).toLocaleString() : "—"}</div>
        {report.doctor && <div>Doctor: {report.doctor.name} ({report.doctor.doctor_id})</div>}
      </div>
      <div className="panel"><h3>4. Main complaint</h3><p>{report.main_complaint?.text || "Not recorded"}<Origin origin={report.main_complaint?.origin} /><Prov source={report.main_complaint?.provenance} /></p></div>
      <div className="panel"><h3>5. Current symptoms and history of present illness</h3>
        {report.history_of_present_illness?.length ? <ul>{report.history_of_present_illness.map((h) => <li key={h.field}><b>{h.field.replace(/_/g, " ")}:</b> {h.skipped ? <em className="muted">{h.text}</em> : h.text}<Origin origin={h.origin} /><Prov source={h.provenance} /></li>)}</ul> : <p className="muted">No additional answers recorded.</p>}
      </div>
      <div className="panel"><h3>6. Relevant medical history <Origin origin="saved_profile" /></h3>
        <p className="muted small">Background from the patient's saved profile, shared only because the patient chose to. It is not part of today's symptoms.</p>
        <Entries items={report.relevant_medical_history?.medical_history} empty="Medical history was not shared." />
        <Entries items={report.relevant_medical_history?.surgery_history} empty="Surgery history was not shared." />
        <h4>Family history</h4>
        {report.relevant_medical_history?.family_history ? <FamilyHistoryView family={report.relevant_medical_history.family_history} /> : <p className="muted">Family history was not shared.</p>}
        <h4>Personal history</h4>
        {report.relevant_medical_history?.personal_history ? <PersonalHistoryView personal={report.relevant_medical_history.personal_history} /> : <p className="muted">Personal history was not shared.</p>}
      </div>
      <div className="panel"><h3>7. Current medications</h3><Entries items={report.current_medications} empty="No medications shared." /></div>
      <div className="panel"><h3>8. Allergies</h3><Entries items={report.allergies} empty="No allergies shared." /></div>
      <div className="panel"><h3>9. Relevant document findings</h3>
        {report.document_findings?.length ? report.document_findings.map((f) => <Finding key={f.document_id} finding={f} />) : <p className="muted">No documents were shared with this consultation.</p>}
      </div>
      <div className="panel"><h3>10. Risk flags</h3><FlagList flags={report.risk_flags} /><p className="muted small">Risk flags support clinical attention. They are not diagnoses.</p></div>
      <div className="panel"><h3>11. Patient-confirmed information</h3>
        {report.patient_confirmed_information?.length ? <ul>{report.patient_confirmed_information.map((c, i) => <li key={i}>{c.text}<Prov source={c.provenance} /></li>)}</ul> : <p className="muted">No documents confirmed for this consultation.</p>}
      </div>
      <div className="panel"><h3>12. Information requiring clarification</h3>
        {report.needs_clarification?.length ? <ul>{report.needs_clarification.map((c, i) => <li key={i}>{c.text}</li>)}</ul> : <p className="muted">Nothing outstanding.</p>}
      </div>
      <p className="muted small">{report.disclaimer}</p>
    </div>
  );
}
