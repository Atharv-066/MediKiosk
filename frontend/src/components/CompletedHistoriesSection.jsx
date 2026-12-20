export default function CompletedHistoriesSection({
  chooseHistoryForOpd,
  patientHistoryIntakes,
}) {
  return (
    <div className="summary-box">
      <h3>Completed History — Your Choice</h3>
      <p>Completed history is saved separately. It is not automatically sent to a doctor. Choose a completed history only when you want to continue to Instant OPD.</p>
      {patientHistoryIntakes.length === 0 ? <p>No completed history intakes yet.</p> : patientHistoryIntakes.map((intake) => (
        <div key={intake.intake_id} className="summary-box" style={{ marginTop: "10px" }}>
          <p><strong>Completed:</strong> {intake.completed_at ? new Date(intake.completed_at).toLocaleString() : "Not available"}</p>
          <p><strong>Current complaint:</strong> {intake.chief_complaint || "Not recorded"}</p>
          <p><strong>Status:</strong> {intake.status === "history_completed" ? "History saved — not submitted to OPD" : `Submitted to OPD${intake.selected_doctor_id ? ` (${intake.selected_doctor_id})` : ""}`}</p>
          {intake.status === "history_completed" && <button className="secondary-button" onClick={() => chooseHistoryForOpd(intake)}>Choose for Instant OPD →</button>}
        </div>
      ))}
    </div>
  );
}
