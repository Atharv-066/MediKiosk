import { useEffect, useState } from "react";
import { api } from "../api/client";
import { t } from "../i18n";
import { FamilyHistoryView, PersonalHistoryView } from "../components/ProfileView";
import { PERSONAL_LABEL, RELATIVE_LABEL, VALUE_LABEL } from "../components/profileLabels";

const CONDITIONS = [["diabetes", "Diabetes"], ["hypertension", "Hypertension / high blood pressure"], ["heart_disease", "Heart disease"], ["cancer", "Cancer"]];
const PERSONAL_OPTIONS = {
  diet: ["vegetarian", "non_vegetarian", "mixed", "other"], sleep: ["normal", "disturbed", "insufficient", "other"], activity: ["low", "moderate", "high", "other"],
  smoking: ["never", "former", "current", "unknown"], alcohol: ["never", "former", "current", "unknown"], tobacco: ["never", "former", "current", "unknown"],
};
const EXTRAS = { diet: ["details"], sleep: ["details"], activity: ["details"], smoking: ["duration", "frequency", "details"], alcohol: ["duration", "frequency", "details"], tobacco: ["type", "duration", "frequency", "details"] };
const EXTRA_LABEL = { details: "Details (optional)", duration: "Approximate duration (optional)", frequency: "Frequency or amount (optional)", type: "Type of tobacco (optional)" };
const USE_FIELDS = ["smoking", "alcohol", "tobacco"];

const emptyRel = () => ({ relative: "mother", age_at_diagnosis: "", notes: "" });

function buildFamilyDraft(profile) {
  const draft = {};
  profile.family_history.conditions.forEach((condition) => {
    draft[condition.condition] = {
      status: condition.status,
      relatives: condition.relatives.map((relative) => ({
        ...relative,
        age_at_diagnosis: relative.age_at_diagnosis ?? "",
        notes: relative.notes ?? "",
      })),
      notes: condition.notes ?? "",
    };
  });
  return draft;
}

function buildPersonalDraft(profile) {
  const draft = {};
  Object.keys(PERSONAL_OPTIONS).forEach((key) => {
    draft[key] = {
      ...(profile.personal_history.fields[key] || { value: "not_provided" }),
    };
  });
  return draft;
}

function FamilyForm({ patientId, profile, onSaved }) {
  const [draft, setDraft] = useState(() => buildFamilyDraft(profile));
  const [hereditary, setHereditary] = useState({ name: "", status: "not_provided", relatives: [], notes: "" });
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  const set = (key, patch) => setDraft((cur) => ({ ...cur, [key]: { ...cur[key], ...patch } }));
  const entry = (condition, d, name) => ({
    condition, status: d.status, condition_name: name || null, notes: d.notes || null,
    relatives: d.status === "yes" ? d.relatives.map((r) => ({ relative: r.relative, age_at_diagnosis: r.age_at_diagnosis === "" ? null : Number(r.age_at_diagnosis), notes: r.notes || null })) : [],
  });

  async function save(event) {
    event.preventDefault();
    setBusy(true); setMsg(null);
    // Only answered questions are sent; "Not provided" questions are left exactly as they are.
    const entries = CONDITIONS.filter(([k]) => draft[k]).map(([k]) => entry(k, draft[k]));
    if (hereditary.name.trim() && hereditary.status !== "not_provided") entries.push(entry("hereditary", hereditary, hereditary.name.trim()));
    try {
      const updated = await api(`/api/v1/patients/${encodeURIComponent(patientId)}/profile/family-history`, { method: "PUT", body: { entries } });
      setDraft(buildFamilyDraft(updated));
      onSaved(updated);
      setHereditary({ name: "", status: "not_provided", relatives: [], notes: "" });
      setMsg({ ok: "Family history saved." });
    } catch (e) { setMsg({ error: e.message }); } finally { setBusy(false); }
  }

  const block = (key, label, d, update) => (
    <fieldset key={key} className="panel" style={{ marginBottom: 12 }}>
      <legend><b>{label}</b></legend>
      <div role="radiogroup" aria-label={`${label}: does anyone in your family have this?`}>
        {[["yes", "Yes"], ["no", "No"], ["unknown", "Unknown"], ["not_provided", "Skip / not answered"]].map(([v, l]) => (
          <label key={v} className="chk" style={{ display: "inline-flex", marginRight: 14 }}>
            <input type="radio" name={`fam-${key}`} checked={d.status === v} onChange={() => update({ status: v, relatives: v === "yes" ? (d.relatives.length ? d.relatives : []) : [] })} />{l}
          </label>
        ))}
      </div>
      {d.status === "yes" && (
        <div>
          <p className="muted small">Which relative? You can add more than one. Leave empty if you are not sure.</p>
          {d.relatives.map((r, i) => (
            <div key={i} className="field-row">
              <select aria-label="Relative" value={r.relative} onChange={(e) => update({ relatives: d.relatives.map((x, j) => (j === i ? { ...x, relative: e.target.value } : x)) })}>
                {Object.entries(RELATIVE_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <input aria-label="Age when diagnosed (optional)" type="number" min="0" max="120" placeholder="Age when diagnosed (optional)" value={r.age_at_diagnosis} onChange={(e) => update({ relatives: d.relatives.map((x, j) => (j === i ? { ...x, age_at_diagnosis: e.target.value } : x)) })} />
              <input aria-label="Notes (optional)" placeholder="Notes (optional)" value={r.notes} onChange={(e) => update({ relatives: d.relatives.map((x, j) => (j === i ? { ...x, notes: e.target.value } : x)) })} />
              <button type="button" className="btn secondary" onClick={() => update({ relatives: d.relatives.filter((_, j) => j !== i) })}>Remove</button>
            </div>
          ))}
          <button type="button" className="btn secondary" onClick={() => update({ relatives: [...d.relatives, emptyRel()] })}>+ Add a relative</button>
          <label htmlFor={`fam-notes-${key}`} style={{ display: "block", marginTop: 8 }}>Additional information (optional)</label>
          <textarea id={`fam-notes-${key}`} value={d.notes} onChange={(e) => update({ notes: e.target.value })} />
        </div>
      )}
    </fieldset>
  );

  return (
    <form onSubmit={save}>
      {CONDITIONS.map(([k, l]) => draft[k] && block(k, l, draft[k], (patch) => set(k, patch)))}
      {block("hereditary", "Other hereditary or genetic conditions", hereditary, (patch) => setHereditary((cur) => ({ ...cur, ...patch })))}
      <label htmlFor="fam-hereditary-name">Name of the condition (needed if you answer Yes, No or Unknown above)</label>
      <input id="fam-hereditary-name" value={hereditary.name} onChange={(e) => setHereditary({ ...hereditary, name: e.target.value })} placeholder="For example thalassemia" />
      {msg?.error && <div className="notice error" role="alert">{msg.error}</div>}
      {msg?.ok && <div className="notice success" role="status">{msg.ok}</div>}
      <p><button className="btn ok" disabled={busy}>{busy ? "Saving…" : "Save family history"}</button></p>
    </form>
  );
}

function PersonalForm({ patientId, profile, onSaved }) {
  const [draft, setDraft] = useState(() => buildPersonalDraft(profile));
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, patch) => setDraft((cur) => ({ ...cur, [k]: { ...cur[k], ...patch } }));

  async function save(event) {
    event.preventDefault();
    setBusy(true); setMsg(null);
    const body = {};
    for (const [k, d] of Object.entries(draft)) {
      if (d.value === "not_provided" && !profile.personal_history.fields[k] ) continue;
      const habit = { value: d.value };
      if (d.value !== "not_provided" && !(USE_FIELDS.includes(k) && ["never", "unknown"].includes(d.value))) EXTRAS[k].forEach((x) => { if (d[x]) habit[x] = d[x]; });
      body[k] = habit;
    }
    if (!Object.keys(body).length) { setMsg({ error: "Choose at least one answer to save." }); setBusy(false); return; }
    try {
      const updated = await api(`/api/v1/patients/${encodeURIComponent(patientId)}/profile/personal-history`, { method: "PUT", body });
      setDraft(buildPersonalDraft(updated));
      onSaved(updated);
      setMsg({ ok: "Personal history saved." });
    } catch (e) { setMsg({ error: e.message }); } finally { setBusy(false); }
  }

  return (
    <form onSubmit={save}>
      {Object.entries(PERSONAL_OPTIONS).map(([k, options]) => {
        const d = draft[k] || { value: "not_provided" };
        const showExtras = d.value !== "not_provided" && (!USE_FIELDS.includes(k) || ["former", "current"].includes(d.value));
        return (
          <fieldset key={k} className="panel" style={{ marginBottom: 12 }}>
            <legend><b>{PERSONAL_LABEL[k]}</b></legend>
            <div role="radiogroup" aria-label={PERSONAL_LABEL[k]}>
              {[...options, "not_provided"].map((v) => (
                <label key={v} className="chk" style={{ display: "inline-flex", marginRight: 14 }}>
                  <input type="radio" name={`pers-${k}`} checked={d.value === v} onChange={() => set(k, { value: v })} />{v === "not_provided" ? "Skip / not provided" : VALUE_LABEL[v]}
                </label>
              ))}
            </div>
            {showExtras && EXTRAS[k].map((x) => (
              <div key={x}><label htmlFor={`pers-${k}-${x}`}>{EXTRA_LABEL[x]}</label><input id={`pers-${k}-${x}`} value={d[x] || ""} onChange={(e) => set(k, { [x]: e.target.value })} /></div>
            ))}
          </fieldset>
        );
      })}
      {msg?.error && <div className="notice error" role="alert">{msg.error}</div>}
      {msg?.ok && <div className="notice success" role="status">{msg.ok}</div>}
      <p><button className="btn ok" disabled={busy}>{busy ? "Saving…" : "Save personal history"}</button></p>
    </form>
  );
}

// "My Medical History": the patient's reusable health profile. It is NOT a consultation and sends nothing to a doctor.
export default function MedicalProfileScreen({ patientUser, patientRecord, language, setScreen }) {
  const patientId = patientUser?.patientId;
  const [tab, setTab] = useState("review");
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    async function fetchProfile() {
      try {
        const result = await api(`/api/v1/patients/${encodeURIComponent(patientId)}/profile`);
        if (active) {
          setProfile(result);
          setError("");
        }
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    fetchProfile();
    return () => { active = false; };
  }, [patientId]);

  const list = (items, empty) => (items?.length ? <ul>{items.map((e) => <li key={e.id || e.text}>{e.text}</li>)}</ul> : <p className="muted">{empty}</p>);

  return (
    <div className="portal-shell">
      <div className="portal-top patient"><strong>{t(language, "myHistoryTitle")}</strong><span className="who">Patient {patientId} · saved health profile</span></div>
      <div className="portal-body">
        <div className="notice">This is your <b>saved health profile</b>. It is reused for every consultation. Saving it does not start a consultation and nothing is sent to a doctor. You choose what to share each time you use Instant OPD.</div>
        <div className="tabs" role="tablist">
          {[["review", "Review"], ["family", "Family history"], ["personal", "Personal history"]].map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>
          ))}
        </div>
        {error && <div className="notice error" role="alert">{error}</div>}
        {!profile && !error && <div className="empty">Loading your profile…</div>}
        {profile && tab === "review" && (
          <>
            <div className="panel"><h3>Family history <span className="muted small">({profile.family_history.answered} of {profile.family_history.total} questions answered)</span></h3>
              <FamilyHistoryView family={profile.family_history} />
              <button className="btn secondary" onClick={() => setTab("family")}>Add or update family history</button></div>
            <div className="panel"><h3>Personal history <span className="muted small">({profile.personal_history.answered} of {profile.personal_history.total} answered)</span></h3>
              <PersonalHistoryView personal={profile.personal_history} />
              <button className="btn secondary" onClick={() => setTab("personal")}>Add or update personal history</button></div>
            <div className="panel"><h3>Existing medical records</h3>
              <h4>Medical conditions</h4>{list(patientRecord?.medical_history, "None recorded.")}
              <h4>Previous surgeries</h4>{list(patientRecord?.surgery_history, "None recorded.")}
              <h4>Current medications</h4>{list(patientRecord?.medications, "None recorded.")}
              <h4>Allergies</h4>{list(patientRecord?.allergies, "None recorded.")}
              <p className="muted small">{patientRecord?.documents?.length || 0} uploaded document(s). Conditions, surgeries, medicines, allergies and documents are managed in the Patient Portal.</p>
              <button className="btn secondary" onClick={() => setScreen("patientPortal")}>Open them in the Patient Portal</button></div>
          </>
        )}
        {profile && tab === "family" && <div className="panel"><h3>Family history</h3><p className="muted">Skip anything you do not know. "Unknown" and "Skip" are saved differently from "No".</p><FamilyForm patientId={patientId} profile={profile} onSaved={(p) => { setProfile(p); }} /></div>}
        {profile && tab === "personal" && <div className="panel"><h3>Personal history</h3><p className="muted">Your usual habits over time, not the problem you have today. All questions are optional.</p><PersonalForm patientId={patientId} profile={profile} onSaved={(p) => { setProfile(p); }} /></div>}
        <button className="btn secondary" onClick={() => setScreen("patientPortal")}>← Back to Patient Portal</button>
      </div>
    </div>
  );
}
