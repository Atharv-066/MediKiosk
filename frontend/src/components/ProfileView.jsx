import { RELATIVE_LABEL, PERSONAL_LABEL, VALUE_LABEL } from "./profileLabels";
// Read-only display of the saved profile (family + personal history).
// The four states are always visible and never merged: Yes, No, Unknown, Not provided.
const STATE_LABEL = { yes: "Yes", no: "No", unknown: "Unknown", not_provided: "Not provided" };

export function StateBadge({ status, label }) {
  const cls = status === "yes" ? "warn" : status === "no" ? "ok" : status === "unknown" ? "info" : "";
  return <span className={`badge ${cls}`} data-state={status}>{label || STATE_LABEL[status] || VALUE_LABEL[status] || status}</span>;
}

function FamilyRow({ item }) {
  return (
    <li>
      <b>{item.label}:</b> <StateBadge status={item.status} />
      {item.status === "yes" && (item.relatives?.length
        ? <span> — {item.relatives.map((r) => `${RELATIVE_LABEL[r.relative] || r.relative}${r.age_at_diagnosis != null ? ` (diagnosed at ${r.age_at_diagnosis})` : ""}${r.notes ? ` – ${r.notes}` : ""}`).join("; ")}</span>
        : <span className="muted"> — relative not specified</span>)}
      {item.notes && <span className="muted"> · {item.notes}</span>}
    </li>
  );
}

export function FamilyHistoryView({ family }) {
  if (!family) return null;
  return (
    <div>
      <ul>
        {family.conditions.map((c) => <FamilyRow key={c.condition} item={c} />)}
        {family.hereditary?.map((h) => <FamilyRow key={h.label} item={h} />)}
      </ul>
    </div>
  );
}

export function PersonalHistoryView({ personal }) {
  if (!personal) return null;
  return (
    <ul>
      {Object.entries(PERSONAL_LABEL).map(([key, label]) => {
        const f = personal.fields[key] || { value: "not_provided" };
        const extras = ["type", "duration", "frequency", "details"].filter((k) => f[k]).map((k) => `${k}: ${f[k]}`).join(", ");
        return <li key={key}><b>{label}:</b> <StateBadge status={f.value} label={VALUE_LABEL[f.value]} />{extras && <span className="muted"> — {extras}</span>}</li>;
      })}
    </ul>
  );
}
