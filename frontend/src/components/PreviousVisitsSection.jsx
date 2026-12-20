export default function PreviousVisitsSection({
  patientRecord,
}) {
  return (
    <div className="summary-box">
      <h3>Previous Visits</h3>

      {patientRecord.visits?.length > 0 ? (
        patientRecord.visits.map(
          (visit, index) => (
            <div
              key={visit.visit_id || index}
              style={{
                marginBottom: "12px",
                paddingBottom: "12px",
                borderBottom:
                  "1px solid #e5e7eb",
              }}
            >
              <p>
                <strong>
                  Visit {index + 1}
                </strong>
              </p>

              <p>
                <strong>Date:</strong>{" "}
                {visit.date
                  ? new Date(
                      visit.date
                    ).toLocaleString()
                  : "Not available"}
              </p>

              <p>
                <strong>
                  Chief Complaint:
                </strong>{" "}
                {visit.chief_complaint ||
                  "Not recorded"}
              </p>
            </div>
          )
        )
      ) : (
        <p>
          No previous visits recorded yet.
        </p>
      )}
    </div>
  );
}
