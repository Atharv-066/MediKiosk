export default function ConsentScreen({
  createSession,
  loading,
  setScreen,
}) {
  return (
    <div className="kiosk">
      <div className="consent-card">
        <div className="logo small">M</div>

        <p className="step-label">CONSENT</p>

        <h1>Before we begin</h1>

        <div className="consent-box">
          <h2>Your information</h2>

          <p>
            This starts a <strong>new Instant OPD consultation</strong>.
            MediKiosk will ask about the health problem you have now:
            when it started, how severe it is and related symptoms.
          </p>

          <p>
            Your saved health profile (family and personal history) is not
            changed by this consultation, and nothing is shared with a doctor
            until you review the report and confirm.
          </p>

          <p>
            You can stop the process at any time.
          </p>
        </div>

        <div className="consent-actions">
          <button
            className="secondary-button"
            onClick={() => setScreen("patientPortal")}
          >
            ← Back
          </button>

          <button
            className="primary-button"
            onClick={createSession}
            disabled={loading}
          >
            {loading
              ? "Creating Session..."
              : "I Understand & Continue →"}
          </button>
        </div>

        <p className="privacy">
          🔒 Your information is collected with your consent.
        </p>
      </div>
    </div>
  );
}
