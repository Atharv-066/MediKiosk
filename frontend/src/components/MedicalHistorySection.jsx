export default function MedicalHistorySection({
  listening,
  medicalHistoryInput,
  patientRecord,
  recordSaving,
  recordVoiceInput,
  saveMedicalHistory,
  setMedicalHistoryInput,
}) {
  return (
    <div className="summary-box">
    <h3>Medical History</h3>

    {patientRecord.medical_history?.length > 0 ? (
      patientRecord.medical_history.map(
        (item, index) => (
          <p key={index}>
            • {item.text}
          </p>
        )
      )
    ) : (
      <p>No medical history recorded.</p>
    )}

    <div style={{ marginTop: "16px" }}>
      <div
    style={{
      display: "flex",
      gap: "10px",
      alignItems: "center",
      marginTop: "16px",
    }}
    >
    <input
      type="text"
      placeholder="Enter your medical history"
      value={medicalHistoryInput}
      onChange={(e) =>
        setMedicalHistoryInput(e.target.value)
      }
      style={{
        flex: 1,
        padding: "12px",
        borderRadius: "8px",
        border: "1px solid #d1d5db",
        boxSizing: "border-box",
      }}
    />

    <button
      type="button"
      className={
        listening
          ? "voice-button listening"
          : "voice-button"
      }
      onClick={() =>
        recordVoiceInput(setMedicalHistoryInput)
      }
      aria-label="Speak medical history"
      title="Speak medical history"
    >
      {listening ? "🔴" : "🎤"}
    </button>
    </div>

    <button
    className="primary-button full-width"
    onClick={saveMedicalHistory}
    disabled={recordSaving}
    style={{ marginTop: "10px" }}
    >
    {recordSaving
      ? "Saving..."
      : "Save Medical History"}
    </button>
    </div>
    </div>
  );
}
