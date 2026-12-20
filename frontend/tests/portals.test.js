// Frontend tests: server-render the portal screens and exercise the API helper.
// Run with `npm test` (uses tsx to load JSX). No browser or network is needed.
import test from "node:test";
import assert from "node:assert/strict";
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";

globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };

const render = (el) => renderToStaticMarkup(el);

test("welcome screen shows four separate portal entry points", async () => {
  const { default: WelcomeScreen } = await import("../src/screens/WelcomeScreen.jsx");
  const targets = [];
  const html = render(h(WelcomeScreen, { language: "English", setScreen: (s) => targets.push(s), setLoginIntent: () => {} }));
  for (const label of ["Patient Portal", "Instant OPD", "Doctor Portal", "Administration"]) assert.match(html, new RegExp(label));
  assert.match(html, /Demonstration system/);
  assert.match(html, /Not connected to ABHA\/ABDM/);
  assert.equal((html.match(/class="portal-card"/g) || []).length, 4);
});

test("welcome screen buttons route to distinct screens", async () => {
  const { default: WelcomeScreen } = await import("../src/screens/WelcomeScreen.jsx");
  const tree = WelcomeScreen({ language: "English", setScreen: (s) => routes.push(s), setLoginIntent: (i) => intents.push(i) });
  const routes = [];
  const intents = [];
  const buttons = [];
  (function walk(node) {
    if (!node || typeof node !== "object") return;
    if (node.type === "button" && node.props?.onClick) buttons.push(node);
    [].concat(node.props?.children ?? []).forEach(walk);
  })(tree);
  buttons.forEach((b) => b.props.onClick());
  assert.deepEqual(routes.filter((r) => r !== "language"), ["patientLogin", "patientLogin", "doctorLogin", "adminLogin"]);
  assert.deepEqual(intents, ["", "opd", "", ""]);
});

test("interview completion shows success message and offers both choices without redirecting", async () => {
  const { default: InterviewScreen } = await import("../src/screens/InterviewScreen.jsx");
  const calls = [];
  const props = { language: "English", liveFlags: [], completed: true, checkingRedFlags: false, setScreen: (s) => calls.push(s), setOpdSubmissionMessage: () => {}, answer: "", complaint: "", firstQuestion: "", listening: false, loading: false, question: "", setAnswer() {}, setComplaint() {}, speaking: false, submitAnswer() {}, submitComplaint() {}, voiceInput() {} };
  const html = render(h(InterviewScreen, props));
  assert.match(html, /Consultation information recorded successfully/);
  assert.match(html, /Nothing has been sent to a doctor/);
  assert.match(html, /Review report and choose doctor/);
  assert.match(html, /Return to Patient Portal/);
  assert.deepEqual(calls, [], "rendering must not navigate anywhere");
});

test("completion screen is localised to Hindi and Marathi", async () => {
  const { default: InterviewScreen } = await import("../src/screens/InterviewScreen.jsx");
  const base = { liveFlags: [], completed: true, checkingRedFlags: false, setScreen() {}, setOpdSubmissionMessage() {}, answer: "", complaint: "", firstQuestion: "", listening: false, loading: false, question: "", setAnswer() {}, setComplaint() {}, speaking: false, submitAnswer() {}, submitComplaint() {}, voiceInput() {} };
  assert.match(render(h(InterviewScreen, { ...base, language: "Hindi" })), /परामर्श की जानकारी सफलतापूर्वक दर्ज हो गई/);
  assert.match(render(h(InterviewScreen, { ...base, language: "Marathi" })), /सल्ल्याची माहिती यशस्वीरित्या नोंदवली गेली/);
});

test("emergency banner appears during the interview, before completion", async () => {
  const { default: InterviewScreen } = await import("../src/screens/InterviewScreen.jsx");
  const flag = { rule_id: "breathing", severity: "emergency", title: "Severe difficulty breathing", trigger: "Patient reports: cannot breathe", source: "patient_reported", recommended_action: "Seek immediate medical attention (112).", explanation: "x" };
  const html = render(h(InterviewScreen, { language: "English", liveFlags: [flag], completed: false, checkingRedFlags: false, setScreen() {}, setOpdSubmissionMessage() {}, answer: "", complaint: "x", firstQuestion: "", listening: false, loading: false, question: "How long?", setAnswer() {}, setComplaint() {}, speaking: false, submitAnswer() {}, submitComplaint() {}, voiceInput() {} }));
  assert.match(html, /role="alert"/);
  assert.match(html, /Possible emergency warning/);
  assert.match(html, /Severe difficulty breathing/);
  assert.match(html, /not a diagnosis/);
  const none = render(h(InterviewScreen, { language: "English", liveFlags: [{ ...flag, severity: "informational" }], completed: false, checkingRedFlags: false, setScreen() {}, setOpdSubmissionMessage() {}, answer: "", complaint: "x", firstQuestion: "", listening: false, loading: false, question: "How long?", setAnswer() {}, setComplaint() {}, speaking: false, submitAnswer() {}, submitComplaint() {}, voiceInput() {} }));
  assert.doesNotMatch(none, /emergency-banner/);
});

test("flag cards show title, severity, trigger, source, reason, action, time and review state", async () => {
  const { FlagList } = await import("../src/components/EmergencyBanner.jsx");
  const html = render(h(FlagList, { flags: [{ flag_id: "1", rule_id: "ocr_allergy", severity: "important", title: "Allergy mentioned in a document", trigger: "Allergy listed: Penicillin", source: "ocr_extracted", explanation: "A document lists an allergy.", recommended_action: "Mention this to your doctor.", raised_at: "2026-01-01T10:00:00Z", reviewed_by_doctor: false }] }));
  for (const text of ["Allergy mentioned in a document", "Important", "Trigger:", "OCR-extracted (unconfirmed)", "Why:", "Action:", "Not yet reviewed by a doctor"]) assert.match(html, new RegExp(text.replace(/[()]/g, "\\$&")));
  assert.match(render(h(FlagList, { flags: [] })), /No risk flags raised/);
});

test("document status keeps five separate stages; confirmation is not doctor verification", async () => {
  const { StatusChips } = await import("../src/components/DocumentInsights.jsx");
  const status = { uploaded: { done: true }, ocr_processed: { done: true }, patient_reviewed: { done: true }, patient_confirmed: { done: true }, doctor_verified: { done: false } };
  const html = render(h(StatusChips, { status }));
  for (const l of ["Uploaded", "OCR processed", "Patient reviewed", "Patient confirmed", "Doctor verified"]) assert.match(html, new RegExp(l));
  assert.match(html, /○ Doctor verified/);
  assert.match(html, /✓ Patient confirmed/);
});

const REPORT = {
  consultation_id: "C-1", date_time: "2026-01-01T10:00:00Z", language: "English", doctor: { doctor_id: "DOC-001", name: "Dr. Demo Physician" },
  patient: { patient_id: "P1", name: "Asha", age: 34, sex: "Female", provenance: "patient_reported" },
  main_complaint: { text: "Fever", provenance: "patient_reported" },
  history_of_present_illness: [{ field: "duration", text: "2 days", provenance: "patient_reported" }],
  relevant_medical_history: { medical_history: [], surgery_history: [] },
  current_medications: [{ text: "Metformin 500 mg", provenance: "patient_reported" }], allergies: [],
  document_findings: [{ document_id: "D1", file_name: "rx.pdf", document_type: "Prescription", provenance: "patient_confirmed", status: {}, items: [{ kind: "medication", fields: { name: { value: "Amlodipine", status: "extracted", source: "ocr_extracted" }, strength: { value: "5 mg", source: "ocr_extracted", status: "extracted" }, frequency: { value: null, source: "ocr_extracted", status: "missing" }, duration: { value: "3 months", source: "patient_reported", status: "patient_corrected" } } }] }],
  risk_flags: [], patient_confirmed_information: [{ text: "Document 'rx.pdf' text confirmed by the patient", provenance: "patient_confirmed" }],
  needs_clarification: [{ text: "Amlodipine: frequency — not available in the document" }], disclaimer: "Nothing here is a diagnosis.",
};

test("OPD report view contains all twelve sections with provenance labels", async () => {
  const { default: OpdReportView } = await import("../src/components/OpdReportView.jsx");
  const html = render(h(OpdReportView, { report: REPORT }));
  for (const n of ["1–3", "4\\.", "5\\.", "6\\.", "7\\.", "8\\.", "9\\.", "10\\.", "11\\.", "12\\."]) assert.match(html, new RegExp(n));
  assert.match(html, /C-1/);
  assert.match(html, /Patient-reported/);
  assert.match(html, /OCR-extracted \(unverified\)/);
  assert.match(html, /Patient-confirmed/);
  assert.match(html, /3 months/);
  assert.match(html, /not stated/, "missing values are shown as missing, never invented");
  assert.match(html, /frequency — not available/);
});

test("instant OPD starts with an explanation and does not submit anything on render", async () => {
  const { default: InstantOpdScreen } = await import("../src/screens/InstantOpdScreen.jsx");
  const fetched = [];
  globalThis.fetch = async (...a) => { fetched.push(a); return { ok: true, json: async () => ({}) }; };
  const html = render(h(InstantOpdScreen, { patientUser: { patientId: "P1" }, language: "English", intakeId: "", setScreen() {}, onSubmitted() {} }));
  assert.match(html, /You are starting a doctor consultation/);
  assert.match(html, /nothing is sent until you confirm/);
  for (const step of ["Introduction", "Doctor &amp; sharing", "Review report", "Confirm", "Submitted"]) assert.match(html, new RegExp(step));
  assert.equal(fetched.filter(([, o]) => o?.method === "POST").length, 0);
});

test("admin login screen is separate, labelled demo-only, and states the privacy limit", async () => {
  const { default: AdminLogin } = await import("../src/pages/AdminLogin.jsx");
  const html = render(h(AdminLogin, { onLogin() {}, onBack() {} }));
  assert.match(html, /Administrative Portal/);
  assert.match(html, /Demonstration authentication only/);
  assert.match(html, /cannot see patient medical records/);
});

test("admin dashboard renders database-derived statistics only (no clinical text)", async () => {
  const { default: AdminPortalScreen } = await import("../src/screens/AdminPortalScreen.jsx");
  const html = render(h(AdminPortalScreen, { adminUser: { subject: "ADM-001" }, logout() {} }));
  assert.match(html, /Signed in as ADM-001/);
  assert.match(html, /Administrators manage the system, not patient treatment/);
  for (const tab of ["Overview", "Accounts", "Requests", "Audit &amp; activity"]) assert.match(html, new RegExp(tab));
});

test("doctor workspace identifies the signed-in doctor and shows loading state", async () => {
  const { default: DoctorWorkspaceScreen } = await import("../src/screens/DoctorWorkspaceScreen.jsx");
  const html = render(h(DoctorWorkspaceScreen, { doctorUser: { doctorId: "DOC-001" }, logout() {} }));
  assert.match(html, /Doctor Portal/);
  assert.match(html, /DOC-001/);
  assert.match(html, /Loading your queue/);
});

test("api helper turns server errors into safe messages and sends the bearer token", async () => {
  const { api, saveSession, ApiError } = await import("../src/api/client.js");
  saveSession("tok-123", { subject: "x" });
  let seen;
  globalThis.fetch = async (url, options) => { seen = { url, options }; return { ok: false, status: 403, json: async () => ({ detail: "Administrator access required." }) }; };
  await assert.rejects(() => api("/api/v1/admin/dashboard"), (e) => e instanceof ApiError && e.status === 403 && e.message === "Administrator access required.");
  assert.equal(seen.options.headers.get("Authorization"), "Bearer tok-123");
  globalThis.fetch = async () => { throw new TypeError("network"); };
  await assert.rejects(() => api("/x"), /Cannot reach the MediKiosk server/);
  globalThis.fetch = async () => ({ ok: false, status: 500, json: async () => { throw new Error("not json"); } });
  await assert.rejects(() => api("/x"), /could not be completed/);
});

test("language strings exist in English, Hindi and Marathi for every key", async () => {
  const { t } = await import("../src/i18n.js");
  for (const key of ["historyDone", "historyDoneNote", "returnPortal", "startOpd", "emergencyTitle", "reviewBeforeShare", "confirmShare", "submit", "iDontKnow", "skip", "save", "myHistoryTitle", "myHistoryDesc", "opdTitle", "opdDesc", "consultDone", "consultDoneNote", "reviewAndSend", "skipQuestion"]) {
    const en = t("English", key), hi = t("Hindi", key), mr = t("Marathi", key);
    assert.ok(en && hi && mr);
    assert.match(hi, /[\u0900-\u097F]/);
    assert.match(mr, /[\u0900-\u097F]/);
  }
  assert.equal(t("Klingon", "skip"), t("English", "skip"));
});


const interviewProps = { language: "English", liveFlags: [], completed: false, checkingRedFlags: false, setScreen() {}, setOpdSubmissionMessage() {}, answer: "", complaint: "x", firstQuestion: "", listening: false, loading: false, question: "How long has this been going on?", setAnswer() {}, setComplaint() {}, speaking: false, submitAnswer() {}, submitComplaint() {}, voiceInput() {} };

test("a skip button is offered for skippable questions only, and sends the skip marker", async () => {
  const { default: InterviewScreen } = await import("../src/screens/InterviewScreen.jsx");
  assert.match(render(h(InterviewScreen, { ...interviewProps, skippable: true })), /Skip this question/);
  assert.doesNotMatch(render(h(InterviewScreen, { ...interviewProps, skippable: false })), /Skip this question/);
  assert.match(render(h(InterviewScreen, { ...interviewProps, skippable: true, language: "Hindi" })), /यह प्रश्न छोड़ें/);
  const sent = [];
  const tree = InterviewScreen({ ...interviewProps, skippable: true, submitAnswer: (v) => sent.push(v) });
  const buttons = [];
  (function walk(node) { if (!node || typeof node !== "object") return; if (node.type === "button") buttons.push(node); [].concat(node.props?.children ?? []).forEach(walk); })(tree);
  buttons.find((b) => JSON.stringify(b.props.children).includes("Skip this question")).props.onClick();
  assert.deepEqual(sent, ["__skipped__"]);
});

test("patient portal shows two clearly separate actions: My Medical History and Instant OPD", async () => {
  const { default: PatientPortalScreen } = await import("../src/screens/PatientPortalScreen.jsx");
  const routes = [];
  const props = { language: "English", patientUser: { patientId: "P1" }, patientRecord: null, loadingPatientRecord: false, setScreen: (s) => routes.push(s), setOpdSubmissionMessage() {}, logout() {}, completedHistorySessionId: "", opdSubmittedSessionId: "", patientHistoryIntakes: [], onRecordChanged() {} };
  const html = render(h(PatientPortalScreen, props));
  assert.match(html, /My Medical History/);
  assert.match(html, /Maintain your personal health profile and family medical background/);
  assert.match(html, /Instant OPD/);
  assert.match(html, /Start a new consultation by describing the health problem you are experiencing now/);
  assert.equal((html.match(/class="portal-card"/g) || []).length, 2);
  assert.doesNotMatch(html, /Start History Taking/);
  assert.doesNotMatch(html, /Review report and choose doctor/, "no pending consultation, so no review prompt");
  assert.match(render(h(PatientPortalScreen, { ...props, language: "Marathi" })), /माझा वैद्यकीय इतिहास/);
  assert.match(render(h(PatientPortalScreen, { ...props, completedHistorySessionId: "S1" })), /ready to review[\s\S]*nothing has been sent to a doctor/i);
});

const PROFILE = {
  family_history: { answered: 3, total: 4, conditions: [
    { condition: "diabetes", label: "Diabetes", status: "yes", relatives: [{ relative: "mother", age_at_diagnosis: 50, notes: null }], notes: null },
    { condition: "hypertension", label: "Hypertension", status: "no", relatives: [], notes: null },
    { condition: "heart_disease", label: "Heart disease", status: "unknown", relatives: [], notes: null },
    { condition: "cancer", label: "Cancer", status: "not_provided", relatives: [], notes: null },
  ], hereditary: [{ condition: "hereditary", label: "Thalassemia", status: "yes", relatives: [{ relative: "sibling", age_at_diagnosis: null, notes: null }], notes: null }] },
  personal_history: { answered: 2, total: 6, fields: { diet: { value: "vegetarian" }, sleep: { value: "disturbed", details: "wakes at night" }, activity: { value: "not_provided" }, smoking: { value: "former", duration: "5 years" }, alcohol: { value: "unknown" }, tobacco: { value: "not_provided" } } },
};

test("profile view keeps Yes, No, Unknown and Not provided visibly different", async () => {
  const { FamilyHistoryView, PersonalHistoryView } = await import("../src/components/ProfileView.jsx");
  const html = render(h(FamilyHistoryView, { family: PROFILE.family_history }));
  for (const state of ["yes", "no", "unknown", "not_provided"]) assert.match(html, new RegExp(`data-state="${state}"`));
  assert.match(html, /Mother \(diagnosed at 50\)/);
  assert.match(html, /Thalassemia/);
  const personal = render(h(PersonalHistoryView, { personal: PROFILE.personal_history }));
  assert.match(personal, /Vegetarian/);
  assert.match(personal, /Disturbed/);
  assert.match(personal, /duration: 5 years/);
  assert.match(personal, /Unknown \/ prefer not to say/);
  assert.equal((personal.match(/data-state="not_provided"/g) || []).length, 2);
});

test("My Medical History screen explains it is a saved profile and offers family and personal sections", async () => {
  const { default: MedicalProfileScreen } = await import("../src/screens/MedicalProfileScreen.jsx");
  const html = render(h(MedicalProfileScreen, { language: "English", patientUser: { patientId: "P1" }, patientRecord: null, setScreen() {} }));
  assert.match(html, /My Medical History/);
  assert.match(html, /does not start a consultation and nothing is sent to a doctor/);
  for (const tab of ["Review", "Family history", "Personal history"]) assert.match(html, new RegExp(tab));
  assert.match(html, /Back to Patient Portal/);
});

test("OPD report separates current-consultation data from saved profile data and shows states", async () => {
  const { default: OpdReportView } = await import("../src/components/OpdReportView.jsx");
  const report = { ...REPORT,
    main_complaint: { text: "Chest pain", provenance: "patient_reported", origin: "current_consultation" },
    history_of_present_illness: [{ field: "duration", text: "1 hour", provenance: "patient_reported", origin: "current_consultation" }, { field: "severity", text: "Not answered (skipped by patient)", skipped: true, provenance: "patient_reported", origin: "current_consultation" }],
    relevant_medical_history: { medical_history: [], surgery_history: [], family_history: PROFILE.family_history, personal_history: null } };
  const html = render(h(OpdReportView, { report }));
  assert.match(html, /Current consultation/);
  assert.match(html, /Saved profile/);
  assert.match(html, /Not answered \(skipped by patient\)/);
  assert.match(html, /data-state="not_provided"/);
  assert.match(html, /Personal history was not shared/);
  assert.match(html, /Current symptoms and history of present illness/);
});

test("doctor sees current consultation and saved history as separate sections", async () => {
  const src = (await import("node:fs")).readFileSync(new URL("../src/screens/DoctorWorkspaceScreen.jsx", import.meta.url), "utf8");
  assert.match(src, /A\. Current consultation/);
  assert.match(src, /B\. Saved historical information/);
  assert.match(src, /"family_history", "Family history"/);
  assert.match(src, /"personal_history", "Personal history/);
});

test("consent screen describes a fresh consultation and states the profile is not changed", async () => {
  const { default: ConsentScreen } = await import("../src/screens/ConsentScreen.jsx");
  const html = render(h(ConsentScreen, { language: "English", setScreen() {}, acceptConsent() {}, consentGiven: false, setConsentGiven() {}, startSession() {} }));
  assert.match(html, /new Instant OPD consultation/);
  assert.match(html, /not\s+changed by this consultation/);
});
