export default function WelcomeScreen({ language, setScreen, setLoginIntent }) {
  const go = (screen, intent = "") => {
    setLoginIntent?.(intent);
    setScreen(screen);
  };
  return (
    <div className="kiosk">
      <div className="welcome-card" style={{ maxWidth: 980 }}>
        <div className="logo">M</div>
        <p className="step-label">LANGUAGE: {language.toUpperCase()}</p>
        <h1>Welcome to MediKiosk</h1>
        <p className="tagline">AI-assisted patient history and clinical information preparation</p>
        <p className="description">
          Build your medical history once, upload your reports, and share only what you choose with the doctor you choose.
        </p>

        <h2 style={{ marginTop: "20px" }}>Choose your portal</h2>
        <div className="portal-cards">
          <div className="portal-card" style={{ "--c": "#6b4bb8" }}>
            <h3>👤 Patient Portal</h3>
            <p>Your health record: history, documents, medicines, allergies and who can see them.</p>
            <button className="primary-button full-width" onClick={() => go("patientLogin")}>Open Patient Portal →</button>
          </div>
          <div className="portal-card" style={{ "--c": "#0e8a7d" }}>
            <h3>⚡ Instant OPD</h3>
            <p>Prepare one consultation for one doctor. You review everything before anything is sent.</p>
            <button className="primary-button full-width" onClick={() => go("patientLogin", "opd")}>Start Instant OPD →</button>
          </div>
          <div className="portal-card" style={{ "--c": "#1f5fbf" }}>
            <h3>🩺 Doctor Portal</h3>
            <p>Your assigned consultations, risk flags and patient-approved history requests.</p>
            <button className="secondary-button full-width" onClick={() => go("doctorLogin")}>Doctor sign-in →</button>
          </div>
          <div className="portal-card" style={{ "--c": "#334155" }}>
            <h3>🛠 Administration</h3>
            <p>Accounts, system statistics and audit monitoring. No patient medical records.</p>
            <button className="secondary-button full-width" onClick={() => go("adminLogin")}>Administrator sign-in →</button>
          </div>
        </div>

        <div className="accessibility">
          <span>🎤 Voice enabled</span>
          <span>🔊 Questions read aloud</span>
          <span>🌐 English · हिन्दी · मराठी</span>
          <span>🔐 Patient-controlled sharing</span>
        </div>
        <p className="muted small" style={{ marginTop: 10 }}>
          Demonstration system with synthetic data. Sign-in is not real identity verification. Not connected to ABHA/ABDM.
        </p>

        <button className="back-button" onClick={() => setScreen("language")}>← Change Language</button>
      </div>
    </div>
  );
}
