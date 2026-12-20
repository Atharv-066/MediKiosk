import EmergencyBanner from "../components/EmergencyBanner";
import { t } from "../i18n";

export default function InterviewScreen({
  language,
  liveFlags,
  skippable,
  answer,
  checkingRedFlags,
  complaint,
  completed,
  firstQuestion,
  listening,
  loading,
  question,
  setAnswer,
  setComplaint,
  setOpdSubmissionMessage,
  setScreen,
  speaking,
  submitAnswer,
  submitComplaint,
  voiceInput,
}) {
  return (
    <div className="kiosk">
      <div className="interview-card">
        <p className="step-label">STEP 3 OF 4</p>

        <div className="progress-container">
          <div
            className="progress-bar"
            style={{
              width: completed
                ? "100%"
                : question
                ? "55%"
                : "35%",
            }}
          />
        </div>

        <h1>Clinical Interview</h1>

        <EmergencyBanner flags={liveFlags} language={language} />

        {completed ? (
          <div className="completion-screen">
            <div className="completion-icon">✓</div>

            <h2>{t(language, "consultDone")}</h2>

            <p>{t(language, "consultDoneNote")}</p>

            {checkingRedFlags ? (
              <p className="completion-note">Completing the safety screening...</p>
            ) : (
              <p className="completion-note">
                You can return to your Patient Portal or choose to continue to Instant OPD when you are ready.
              </p>
            )}

            <button
              className="primary-button full-width"
              onClick={() => {
                setOpdSubmissionMessage("");
                setScreen("opdReview");
              }}
              disabled={checkingRedFlags}
            >
              {t(language, "reviewAndSend")} →
            </button>
            <button
              className="secondary-button full-width"
              style={{ marginTop: "10px" }}
              onClick={() => setScreen("patientPortal")}
            >
              {t(language, "returnPortal")}
            </button>
          </div>
        ) : (
          <div>
<p className="question">
{question || firstQuestion || "Loading question..."}
</p>

            {speaking && (
              <div className="speaking-indicator">
                🔊 Reading question aloud...
              </div>
            )}

<button
className={
  listening
    ? "voice-button listening"
    : "voice-button"
}
onClick={voiceInput}
>
{listening ? "🔴" : "🎤"}
</button>

            <p className="voice-hint">
              {listening
                ? "Listening... speak naturally"
                : "Tap the microphone and speak naturally"}
            </p>

            <div className="divider">
              <span>{question ? "YOUR ANSWER" : "OR"}</span>
            </div>

            <input
              className="complaint-input"
              type="text"
              placeholder={
                question
                  ? "Type your answer"
                  : "Type your main complaint"
              }
              value={question ? answer : complaint}
              onChange={(e) => {
                if (question) {
                  setAnswer(e.target.value);
                } else {
                  setComplaint(e.target.value);
                }
              }}
            />

            <button
              className="primary-button full-width"
              onClick={
                question
                  ? submitAnswer
                  : submitComplaint
              }
              disabled={loading}
            >
              {loading ? "Please wait..." : "Continue →"}
            </button>

            {question && skippable && (
              <button
                className="secondary-button full-width"
                onClick={() => submitAnswer("__skipped__")}
                disabled={loading}
                style={{ marginTop: 8 }}
              >
                {t(language, "skipQuestion")}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
