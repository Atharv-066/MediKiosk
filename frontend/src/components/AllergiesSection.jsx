export default function AllergiesSection({
  allergyInput,
  listening,
  patientRecord,
  recordSaving,
  recordVoiceInput,
  saveAllergy,
  setAllergyInput,
}) {
  return (
    <div className="summary-box">
    <h3>Allergies</h3>

    {patientRecord.allergies?.length > 0 ? (
      patientRecord.allergies.map(
        (item, index) => (
          <p key={index}>
            • {item.text}
          </p>
        )
      )
    ) : (
      <p>No allergies recorded.</p>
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
      placeholder="Enter allergy"
      value={allergyInput}
      onChange={(e) =>
        setAllergyInput(e.target.value)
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
        recordVoiceInput(setAllergyInput)
      }
      aria-label="Speak allergy"
      title="Speak allergy"
    >
      {listening ? "🔴" : "🎤"}
    </button>
    </div>

    <button
    className="primary-button full-width"
    onClick={saveAllergy}
    disabled={recordSaving}
    style={{ marginTop: "10px" }}
    >
    {recordSaving
      ? "Saving..."
      : "Save Allergy"}
    </button>
    </div>
    </div>
  );
}
