
export default function PatientDetailsScreen({
  age,
  name,
  sessionId,
  setAge,
  setName,
  setSex,
  sex,
  startInterview,
  savePatientProfile,
  loading,
}) {
  const hasActiveSession = Boolean(sessionId);

  return (
    <div className="kiosk">
      <div className="patient-card">
        <div className="logo small">M</div>

        <p className="step-label">
          {hasActiveSession ? "STEP 2 OF 4" : "PATIENT PROFILE"}
        </p>

        <h1>Patient Information</h1>

        <p>
          {hasActiveSession
            ? "Please confirm your basic information before we begin your clinical interview."
            : "Please provide or confirm your basic information to continue to your patient portal."}
        </p>

        <div className="form-group">
          <label>Full Name</label>
          <input
            type="text"
            placeholder="Enter your name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>

        <div className="form-row">
          <div className="form-group">
            <label>Age</label>
            <input
              type="number"
              min="0"
              max="150"
              placeholder="Age"
              value={age}
              onChange={(e) => setAge(e.target.value)}
            />
          </div>

          <div className="form-group">
            <label>Sex</label>
            <select
              value={sex}
              onChange={(e) => setSex(e.target.value)}
            >
              <option value="" disabled>
                Select
              </option>
              <option value="Male">Male</option>
              <option value="Female">Female</option>
              <option value="Other">Other</option>
              <option value="Prefer not to say">
                Prefer not to say
              </option>
            </select>
          </div>
        </div>

        {hasActiveSession && (
          <p className="session-info">
            ✓ Session created successfully
          </p>
        )}

        <button
          className="primary-button full-width"
          disabled={loading}
          onClick={
            hasActiveSession ? startInterview : savePatientProfile
          }
        >
          {loading
            ? "Please wait..."
            : hasActiveSession
              ? "Continue to Clinical Interview →"
              : "Save & Continue →"}
        </button>
      </div>
    </div>
  );
}
