import { languages } from "../constants";

export default function LanguageScreen({
  setLanguage,
  setScreen,
}) {
  return (
    <div className="kiosk">
      <div className="language-card">
        <div className="logo">M</div>

        <p className="step-label">WELCOME TO MEDIKIOSK</p>

        <h1>Select your language</h1>

        <p>
          Choose the language you are most comfortable speaking.
        </p>

        <div className="language-grid">
          {languages.map(([code, native]) => (
            <button
              key={code}
              onClick={() => {
                setLanguage(code);
                setScreen("welcome");
              }}
            >
              {native}
            </button>
          ))}
        </div>

        <p className="privacy">
          🌐 Your selected language will be used throughout the
          clinical intake.
        </p>
      </div>
    </div>
  );
}
