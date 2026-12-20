
import { useState } from "react";

export default function PatientConsentScreen({ setScreen }) {
  const [agreed, setAgreed] = useState(false);

  function handleContinue(event) {
    event.preventDefault();

    if (!agreed) return;

    setScreen("patient");
  }

  return (
    <div className="kiosk">
      <div className="consent-card">
        <div className="logo small">M</div>

        <p className="step-label">PATIENT AGREEMENT</p>

        <h1>Before we continue</h1>

        <div className="consent-box">
          <h2>Your information and privacy</h2>

          <p>
            MediKiosk collects the information you provide to create
            and maintain your patient profile and support the services
            you choose to use.
          </p>

          <p>
            Your profile may include personal details and health
            information that you provide or choose to save.
          </p>

          <p>
            You will be asked for separate consent before starting
            an Instant OPD consultation. You can review your
            information before confirming an OPD submission.
          </p>

          <p>
            Please provide accurate information. If you do not wish
            to continue, you can go back.
          </p>
        </div>

        <form onSubmit={handleContinue}>
          <label className="consent-agreement">
            <input
              type="checkbox"
              checked={agreed}
              onChange={(event) => setAgreed(event.target.checked)}
            />

            <span>
              I have read and understood the above information and
              agree to continue using MediKiosk.
            </span>
          </label>

          <div className="consent-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={() => setScreen("patientLogin")}
            >
              Back
            </button>

            <button
              type="submit"
              className="primary-button"
              disabled={!agreed}
            >
              Agree & Continue →
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
