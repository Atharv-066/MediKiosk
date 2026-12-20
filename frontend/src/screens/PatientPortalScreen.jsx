import AllergiesSection from "../components/AllergiesSection";
import CompletedHistoriesSection from "../components/CompletedHistoriesSection";
import DocumentReviewSection from "../components/DocumentReviewSection";
import { t } from "../i18n";
import { ConsentCenter, HistoryCorrections, VisitsAndAlerts } from "../components/PortalExtras";
import MedicalHistorySection from "../components/MedicalHistorySection";
import MedicationsSection from "../components/MedicationsSection";
import PreviousVisitsSection from "../components/PreviousVisitsSection";
import SurgeryHistorySection from "../components/SurgeryHistorySection";

export default function PatientPortalScreen({
  allergyInput,
  chooseHistoryForOpd,
  completedHistorySessionId,
  confirmPatientDocument,
  confirmingDocumentId,
  documentReviewTexts,
  documentUploadError,
  language,
  listening,
  onRecordChanged,
  loadingPatientRecord,
  logout,
  medicalHistoryInput,
  medicationInput,
  opdSubmittedSessionId,
  patientHistoryIntakes,
  patientRecord,
  patientUser,
  recordSaving,
  recordVoiceInput,
  saveAllergy,
  saveMedicalHistory,
  saveMedication,
  saveSurgeryHistory,
  selectedDocumentFile,
  selectedDocumentType,
  setAllergyInput,
  setDocumentReviewTexts,
  setDocumentUploadError,
  setMedicalHistoryInput,
  setMedicationInput,
  setOpdSubmissionMessage,
  setScreen,
  setSelectedDocumentFile,
  setSelectedDocumentType,
  setSurgeryHistoryInput,
  surgeryHistoryInput,
  uploadMedicalDocument,
  uploadingDocument,
}) {
return (
  <div className="kiosk patient-portal-page">
    <div className="welcome-card">
      <div className="logo">M</div>

      <p className="step-label">PATIENT PORTAL · MY HEALTH RECORD</p>

      <h1>
        Welcome, {patientUser?.name || "Patient"}
      </h1>

      <p className="description">
        Your MediKiosk patient portal is ready.
      </p>

      {/* =========================
          PATIENT IDENTITY
      ========================= */}

      <div className="summary-section">
        <h2>Patient Identity</h2>

        <div className="summary-grid">
          <div>
            <span>Patient ID</span>
            <strong>
              {patientUser?.patientId || "Demo"}
            </strong>
          </div>

          <div>
            <span>Language</span>
            <strong>{language}</strong>
          </div>

          <div>
            <span>Status</span>
            <strong>Demo ID — not verified</strong>
          </div>
        </div>
      </div>

      {/* =========================
          CLINICAL RECORD
      ========================= */}

      <div className="summary-section">
        <h2>My Clinical Record</h2>

        <div className="portal-cards" aria-label="What would you like to do?">
          <div className="portal-card" style={{ "--c": "#6b4bb8" }}>
            <h3>📋 {t(language, "myHistoryTitle")}</h3>
            <p>{t(language, "myHistoryDesc")}</p>
            <button className="primary-button full-width" onClick={() => setScreen("medicalProfile")}>
              {t(language, "myHistoryTitle")} →
            </button>
          </div>
          <div className="portal-card" style={{ "--c": "#0e8a7d" }}>
            <h3>⚡ {t(language, "opdTitle")}</h3>
            <p>{t(language, "opdDesc")}</p>
            <button className="primary-button full-width" onClick={() => { setOpdSubmissionMessage(""); setScreen("consent"); }}>
              {t(language, "opdTitle")} →
            </button>
          </div>
        </div>
        <p className="muted small">My Medical History is your saved background. Instant OPD is a separate, new consultation about today's problem. Neither sends anything to a doctor until you confirm.</p>

        {loadingPatientRecord ? (
          <div className="summary-box">
            Loading your clinical record...
          </div>
        ) : patientRecord ? (
          <>
            {/* Patient Information */}

            <div className="summary-box">
              <h3>Patient Information</h3>

              <p>
                <strong>Name:</strong>{" "}
                {patientRecord.identity?.name ||
                  "Not provided"}
              </p>

              <p>
                <strong>Age:</strong>{" "}
                {patientRecord.identity?.age ??
                  "Not provided"}
              </p>

              <p>
                <strong>Sex:</strong>{" "}
                {patientRecord.identity?.sex ||
                  "Not provided"}
              </p>
            </div>

            {/* Medical History */}

<MedicalHistorySection
              listening={listening}
              medicalHistoryInput={medicalHistoryInput}
              patientRecord={patientRecord}
              recordSaving={recordSaving}
              recordVoiceInput={recordVoiceInput}
              saveMedicalHistory={saveMedicalHistory}
              setMedicalHistoryInput={setMedicalHistoryInput}
            />

      {/* Surgery History */}

<SurgeryHistorySection
              listening={listening}
              patientRecord={patientRecord}
              recordSaving={recordSaving}
              recordVoiceInput={recordVoiceInput}
              saveSurgeryHistory={saveSurgeryHistory}
              setSurgeryHistoryInput={setSurgeryHistoryInput}
              surgeryHistoryInput={surgeryHistoryInput}
            />
{/* Medications */}

<MedicationsSection
              listening={listening}
              medicationInput={medicationInput}
              patientRecord={patientRecord}
              recordSaving={recordSaving}
              recordVoiceInput={recordVoiceInput}
              saveMedication={saveMedication}
              setMedicationInput={setMedicationInput}
            />

{/* Allergies */}

<AllergiesSection
              allergyInput={allergyInput}
              listening={listening}
              patientRecord={patientRecord}
              recordSaving={recordSaving}
              recordVoiceInput={recordVoiceInput}
              saveAllergy={saveAllergy}
              setAllergyInput={setAllergyInput}
            />
            <HistoryCorrections patientId={patientUser?.patientId} patientRecord={patientRecord} onChanged={onRecordChanged} />
            <DocumentReviewSection
              language={language}
              confirmPatientDocument={confirmPatientDocument}
              confirmingDocumentId={confirmingDocumentId}
              documentReviewTexts={documentReviewTexts}
              documentUploadError={documentUploadError}
              patientRecord={patientRecord}
              selectedDocumentFile={selectedDocumentFile}
              selectedDocumentType={selectedDocumentType}
              setDocumentReviewTexts={setDocumentReviewTexts}
              setDocumentUploadError={setDocumentUploadError}
              setSelectedDocumentFile={setSelectedDocumentFile}
              setSelectedDocumentType={setSelectedDocumentType}
              uploadMedicalDocument={uploadMedicalDocument}
              uploadingDocument={uploadingDocument}
            />

            <ConsentCenter patientId={patientUser?.patientId} />

            <VisitsAndAlerts patientId={patientUser?.patientId} refreshKey={opdSubmittedSessionId} />

            <CompletedHistoriesSection
              chooseHistoryForOpd={chooseHistoryForOpd}
              patientHistoryIntakes={patientHistoryIntakes}
            />

            {/* Previous Visits */}

            <PreviousVisitsSection
              patientRecord={patientRecord}
            />
          </>
        ) : (
          <div className="summary-box">
            No clinical record found yet.
          </div>
        )}
      </div>

      <p className="doctor-note">
        Your saved record holds your medical history, family and personal history,
        surgeries, medicines, allergies and documents. Each Instant OPD consultation is
        kept as a separate visit and does not change this record.
      </p>

      {completedHistorySessionId && opdSubmittedSessionId !== completedHistorySessionId && (
        <div className="summary-box">
          <strong>You have a consultation ready to review.</strong>
          <p>Your answers are saved but nothing has been sent to a doctor.</p>
          <button className="primary-button full-width" onClick={() => { setOpdSubmissionMessage(""); setScreen("opdReview"); }}>
            {t(language, "reviewAndSend")} →
          </button>
        </div>
      )}
      {opdSubmittedSessionId && opdSubmittedSessionId === completedHistorySessionId && (
        <div className="summary-box"><strong>Consultation submitted.</strong><p>You can start another Instant OPD consultation at any time.</p></div>
      )}

      <button
        className="back-button"
        onClick={logout}
      >
        Logout
      </button>
    </div>
  </div>
);
}
