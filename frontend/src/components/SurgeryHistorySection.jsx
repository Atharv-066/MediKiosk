export default function SurgeryHistorySection({
  listening,
  patientRecord,
  recordSaving,
  recordVoiceInput,
  saveSurgeryHistory,
  setSurgeryHistoryInput,
  surgeryHistoryInput,
}) {
  return (
    <div className="summary-box">
    <h3>Surgery History</h3>

    {patientRecord.surgery_history?.length > 0 ? (
      patientRecord.surgery_history.map(
        (item, index) => (
          <p key={index}>
            • {item.text}
          </p>
        )
      )
    ) : (
      <p>No surgery history recorded.</p>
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
      placeholder="Enter your surgery history"
      value={surgeryHistoryInput}
      onChange={(e) =>
        setSurgeryHistoryInput(e.target.value)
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
        recordVoiceInput(setSurgeryHistoryInput)
      }
      aria-label="Speak surgery history"
      title="Speak surgery history"
    >
      {listening ? "🔴" : "🎤"}
    </button>
    </div>

    <button
    className="primary-button full-width"
    onClick={saveSurgeryHistory}
    disabled={recordSaving}
    style={{ marginTop: "10px" }}
    >
    {recordSaving
      ? "Saving..."
      : "Save Surgery History"}
    </button>
    </div>
    </div>
  );
}
