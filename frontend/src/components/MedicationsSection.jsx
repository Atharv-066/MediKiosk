export default function MedicationsSection({
  listening,
  medicationInput,
  patientRecord,
  recordSaving,
  recordVoiceInput,
  saveMedication,
  setMedicationInput,
}) {
  return (
    <div className="summary-box">
    <h3>Medications</h3>

    {patientRecord.medications?.length > 0 ? (
      patientRecord.medications.map(
        (item, index) => (
          <p key={index}>
            • {item.text}
          </p>
        )
      )
    ) : (
      <p>No medications recorded.</p>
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
      placeholder="Enter your medication"
      value={medicationInput}
      onChange={(e) =>
        setMedicationInput(e.target.value)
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
        recordVoiceInput(setMedicationInput)
      }
      aria-label="Speak medication"
      title="Speak medication"
    >
      {listening ? "🔴" : "🎤"}
    </button>
    </div>

    <button
    className="primary-button full-width"
    onClick={saveMedication}
    disabled={recordSaving}
    style={{ marginTop: "10px" }}
    >
    {recordSaving
      ? "Saving..."
      : "Save Medication"}
    </button>
    </div>
    </div>
  );
}
