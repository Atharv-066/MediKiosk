import { useEffect, useState } from "react";
import "./App.css";

import PatientLogin from "./pages/PatientLogin";
import DoctorLogin from "./pages/DoctorLogin";
import AdminLogin from "./pages/AdminLogin";
import AdminPortalScreen from "./screens/AdminPortalScreen";
import DoctorWorkspaceScreen from "./screens/DoctorWorkspaceScreen";
import InstantOpdScreen from "./screens/InstantOpdScreen";
import MedicalProfileScreen from "./screens/MedicalProfileScreen";

import ConsentScreen from "./screens/ConsentScreen";
import PatientConsentScreen from "./screens/PatientConsentScreen";
import InterviewScreen from "./screens/InterviewScreen";
import LanguageScreen from "./screens/LanguageScreen";
import PatientDetailsScreen from "./screens/PatientDetailsScreen";
import PatientPortalScreen from "./screens/PatientPortalScreen";
import WelcomeScreen from "./screens/WelcomeScreen";

import { API, apiFetch, clearSession, getAccessToken, saveSession } from "./api/client";

import { speechCodeFor } from "./utils/speech";

function App() {
  const [screen, setScreen] = useState("language");

  const [language, setLanguage] = useState("");
  const [sessionId, setSessionId] = useState("");

  const [patientUser, setPatientUser] = useState(null);
  const [doctorUser, setDoctorUser] = useState(null);
  const [adminUser, setAdminUser] = useState(null);
  const [skippable, setSkippable] = useState(false);
  const [, setLoginIntent] = useState("");
  const [liveFlags, setLiveFlags] = useState([]);

  const [name, setName] = useState("");
  const [age, setAge] = useState("");
  const [sex, setSex] = useState("");

  const [complaint, setComplaint] = useState("");
  const [question, setQuestion] = useState("");
  const [firstQuestion, setFirstQuestion] = useState("");
  const [field, setField] = useState("");
  const [answer, setAnswer] = useState("");
  const [answers, setAnswers] = useState({});

  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [completed, setCompleted] = useState(false);

const [, setSelectedCase] = useState(null);

const [, setRedFlagResult] = useState(null);
const [checkingRedFlags, setCheckingRedFlags] = useState(false);

const [patientRecord, setPatientRecord] = useState(null);

  const [loadingPatientRecord, setLoadingPatientRecord] = useState(false);
  const [selectedDocumentFile, setSelectedDocumentFile] = useState(null);
  const [selectedDocumentType, setSelectedDocumentType] = useState("Prescription");
  const [uploadingDocument, setUploadingDocument] = useState(false);
  const [documentUploadError, setDocumentUploadError] = useState("");
  const [documentReviewTexts, setDocumentReviewTexts] = useState({});
  const [confirmingDocumentId, setConfirmingDocumentId] = useState("");
  const [, setPatientAccessRequests] = useState([]);
  const [patientHistoryIntakes, setPatientHistoryIntakes] = useState([]);
  const [, setLoadingAccessRequests] = useState(false);
  const [completedHistorySessionId, setCompletedHistorySessionId] = useState("");
  const [, setOpdSubmissionMessage] = useState("");
  const [opdSubmittedSessionId, setOpdSubmittedSessionId] = useState("");
  const [, setHistoryAccessRequest] = useState(null);
  const [, setHistoryAccessStatus] = useState(null);
  const [historySummary, setHistorySummary] = useState(null);
  const [recordSaving, setRecordSaving] = useState(false);

  const [medicalHistoryInput, setMedicalHistoryInput] = useState("");

  const [surgeryHistoryInput, setSurgeryHistoryInput] = useState("");

  const [medicationInput, setMedicationInput] = useState("");

  const [allergyInput, setAllergyInput] = useState("");

  const speechCode = () => speechCodeFor(language);

function speak(text) {
  if (!text || !window.speechSynthesis) {
    return;
  }

  const synth = window.speechSynthesis;

  synth.cancel();

  const languageCode = speechCode();

  const speakNow = () => {
    const voices = synth.getVoices();


    let matchingVoice = voices.find(
      (voice) => voice.lang.toLowerCase() === languageCode.toLowerCase()
    );

    if (!matchingVoice) {
      matchingVoice = voices.find((voice) =>
        voice.lang
          .toLowerCase()
          .startsWith(languageCode.split("-")[0].toLowerCase())
      );
    }

    const message = new SpeechSynthesisUtterance(text);

    message.lang = languageCode;
    message.rate = 0.85;
    message.pitch = 1;
    message.volume = 1;

    if (matchingVoice) {
      message.voice = matchingVoice;
    } else {
      console.warn(
        `No voice found for ${languageCode}. Browser will use its default voice.`
      );
    }

    message.onstart = () => {
      setSpeaking(true);
    };

    message.onend = () => {
      setSpeaking(false);
    };

    message.onerror = (event) => {
      console.error("Speech synthesis error:", event);
      setSpeaking(false);
    };

    synth.speak(message);
  };

  const voices = synth.getVoices();

  if (voices.length > 0) {
    speakNow();
  } else {
    synth.addEventListener("voiceschanged", speakNow, {
      once: true,
    });
  }
}

useEffect(() => {
  const expiresAt = historySummary?.access_expires_at;
  if (!expiresAt) return undefined;
  // Math.max(..., 0): an already-expired approval clears on the next tick.
  const delay = Math.max(new Date(expiresAt).getTime() - Date.now(), 0);
  const timeoutId = window.setTimeout(() => {
    setHistorySummary(null);
    setPatientRecord(null);
    setHistoryAccessStatus("expired");
  }, delay);
  return () => window.clearTimeout(timeoutId);
}, [historySummary]);

useEffect(() => {
  if (screen !== "interview" || completed) {
    return;
  }

  let cancelled = false;

  async function prepareAndSpeakQuestion() {
    if (question) {
      speak(question);
      return;
    }

    const defaultQuestion =
      "What is the main problem or symptom you are experiencing today?";

    const translatedQuestion = await translateQuestion(defaultQuestion);

    if (!cancelled) {
      setFirstQuestion(translatedQuestion);
      speak(translatedQuestion);
    }
  }

  prepareAndSpeakQuestion();

  return () => {
    cancelled = true;
  };
// speak/translateQuestion are re-created every render; listing them would re-speak constantly.
// eslint-disable-next-line react-hooks/exhaustive-deps
}, [screen, question, completed, language]);

  useEffect(() => {
    if (screen !== "interview" && window.speechSynthesis) {
      window.speechSynthesis.cancel();
      const timeoutId = window.setTimeout(() => setSpeaking(false), 0);
      return () => window.clearTimeout(timeoutId);
    }
    return undefined;
  }, [screen]);

  async function translateQuestion(text) {
    if (!text || language === "English") {
      return text;
    }

    try {
      const response = await apiFetch(
        `${API}/api/v1/translation/translate`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            text,
            target_language: language,
          }),
        }
      );

      if (!response.ok) {
        throw new Error("Translation request failed");
      }

      const data = await response.json();

      return data.translated || text;
    } catch (error) {
      console.error("Translation error:", error);

      // If translation fails, keep the original clinical question.
      return text;
    }
  }
 async function createSession() {
  const patientId = patientUser?.patientId?.trim();

  if (!patientId) {
    alert("Patient ID is missing. Please log in again.");
    return;
  }

  try {
    setLoading(true);

    const response = await apiFetch(`${API}/api/v1/sessions`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        language,
        patient_id: patientId,
      }),
    });

    if (!response.ok) {
      throw new Error("Session creation failed");
    }

    const data = await response.json();

    const consentResponse = await apiFetch(`${API}/api/v1/sessions/${encodeURIComponent(data.session_id)}/consent`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ purposes: ["patient_history_intake", "safety_screening", "patient_review_before_optional_opd_submission"] }),
    });
    if (!consentResponse.ok) throw new Error("Your intake consent could not be recorded.");


    setSessionId(data.session_id);
    setScreen("patient");
  } catch (error) {
    console.error(error);

    alert(
      "Could not connect to the MediKiosk backend."
    );
  } finally {
    setLoading(false);
  }
}
async function startInterview() {
  if (!name.trim()) {
    alert("Please enter your name.");
    return;
  }

  if (!age) {
    alert("Please enter your age.");
    return;
  }

  if (!sex) {
    alert("Please select your sex.");
    return;
  }

  if (!sessionId) {
    alert("Session is missing. Please start a new patient session.");
    return;
  }

  const patientId = patientUser?.patientId?.trim();

  if (!patientId) {
    alert("Patient ID is missing. Please log in again.");
    return;
  }

  try {
    setLoading(true);

    // -----------------------------------------
    // 1. Save patient information to the session
    // -----------------------------------------

    const sessionResponse = await apiFetch(
      `${API}/api/v1/sessions/${encodeURIComponent(sessionId)}/patient`,
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          name: name.trim(),
          age: Number(age),
          sex: sex,
        }),
      }
    );

    if (!sessionResponse.ok) {
      throw new Error(
        "Patient information could not be saved to the session."
      );
    }

    await sessionResponse.json(); // consume the body; the patient record below is the source of truth

    // -----------------------------------------
    // 2. Save patient information to the
    //    permanent clinical record
    // -----------------------------------------

    const recordResponse = await apiFetch(
      `${API}/api/v1/patients/${encodeURIComponent(
        patientId
      )}/identity`,
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          name: name.trim(),
          age: Number(age),
          sex: sex,
        }),
      }
    );

    if (!recordResponse.ok) {
      throw new Error(
        "Patient information could not be saved to the clinical record."
      );
    }

    const updatedRecord = await recordResponse.json();


    // Update frontend copy of the clinical record
    setPatientRecord(updatedRecord);

    // -----------------------------------------
    // 3. Reset interview state
    // -----------------------------------------

    setCompleted(false);
    setQuestion("");
    setField("");
    setAnswer("");
    setAnswers({});
    setRedFlagResult(null);
    // A new Instant OPD consultation always starts clean: nothing from a previous one is carried over.
    setComplaint("");
    setLiveFlags([]);
    setSkippable(false);

    // -----------------------------------------
    // 4. Continue to clinical interview
    // -----------------------------------------

    setScreen("interview");
  } catch (error) {
    console.error(
      "Patient information error:",
      error
    );

    alert(
      error.message ||
        "Could not save patient information. Please try again."
    );
  } finally {
    setLoading(false);
  }
}
  async function nextQuestion(newAnswers) {
    try {
      setLoading(true);

      const response = await apiFetch(
        `${API}/api/v1/interview/next-question`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            complaint,
            answers: newAnswers,
          }),
        }
      );

      if (!response.ok) {
        throw new Error("Question request failed");
      }

      const data = await response.json();


      if (data.completed === true) {
  if (window.speechSynthesis) {
    window.speechSynthesis.cancel();
  }

  setSpeaking(false);
  setQuestion("");
  setField("");
  setAnswer("");

  try {
    const completeResponse = await apiFetch(
      `${API}/api/v1/sessions/${encodeURIComponent(sessionId)}/complete`,
      {
        method: "POST",
      }
    );

    if (!completeResponse.ok) {
      throw new Error("Session completion failed");
    }

    const completedSession = await completeResponse.json();
    if (completedSession.history_saved !== true) {
      throw new Error("History completion was acknowledged, but the saved history could not be confirmed.");
    }


    setCompletedHistorySessionId(sessionId);
    setCompleted(true);
    await loadPatientHistoryIntakes(patientUser?.patientId);

    await checkRedFlags();
  } catch (error) {
    console.error("Session completion error:", error);
    alert("The clinical session could not be completed.");
  }

  return;
}

      setCompleted(false);

      const originalQuestion = data.question || "";
      const translatedQuestion = await translateQuestion(originalQuestion);

      setQuestion(translatedQuestion);
      setField(data.field || "");
      setSkippable(Boolean(data.skippable));
      setAnswer("");
    } catch (error) {
      console.error(error);
      alert("Could not get the next clinical question.");
    } finally {
      setLoading(false);
    }
  }

    async function checkRedFlags() {
    if (!sessionId) {
      return;
    }

    try {
      setCheckingRedFlags(true);

      const response = await apiFetch(
        `${API}/api/v1/sessions/${encodeURIComponent(sessionId)}/red-flags`
      );

      if (!response.ok) {
        throw new Error("Red-flag check failed");
      }

      const data = await response.json();


      setRedFlagResult(data);
    } catch (error) {
      console.error("Red-flag assessment error:", error);

      setRedFlagResult({
        has_red_flags: false,
        urgency: "unknown",
        message:
          "Safety screening could not be completed. A clinician should review the history.",
        flags: [],
      });
    } finally {
      setCheckingRedFlags(false);
    }
  }


  // Emergency warnings are shown as soon as an answer is saved, not at the end of the interview.
  async function refreshLiveFlags() {
    try {
      const response = await apiFetch(`${API}/api/v1/sessions/${encodeURIComponent(sessionId)}/red-flags`);
      if (!response.ok) return;
      const data = await response.json();
      setLiveFlags(data.risk_flags || []);
    } catch {
      // The end-of-interview screening still runs; a transient failure here must not block the patient.
    }
  }

  async function submitComplaint() {
    if (!complaint.trim()) {
      alert("Please enter your main symptom or problem.");
      return;
    }

    try {
      setLoading(true);

      const response = await apiFetch(
        `${API}/api/v1/sessions/${encodeURIComponent(sessionId)}`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            chief_complaint: complaint,
          }),
        }
      );

      if (!response.ok) {
        throw new Error("Complaint save failed");
      }

      const emptyAnswers = {};

      setAnswers(emptyAnswers);
      refreshLiveFlags();

      await nextQuestion(emptyAnswers);
    } catch (error) {
      console.error(error);
      alert("Could not save the complaint.");
    } finally {
      setLoading(false);
    }
  }

  // `skipValue` is passed by the "Skip this question" button; it is stored as an explicit
  // "skipped" marker so it is never mistaken for a real answer such as "no".
  async function submitAnswer(skipValue) {
    const skipping = typeof skipValue === "string";
    const answerToSave = skipping ? skipValue : answer;

    if (!answerToSave.trim()) {
      alert("Please provide an answer, or skip this question.");
      return;
    }

    const newAnswers = {
      ...answers,
      [field]: answerToSave,
    };

    try {
      setLoading(true);

      const response = await apiFetch(
        `${API}/api/v1/sessions/${encodeURIComponent(sessionId)}`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            field,
            answer: answerToSave,
          }),
        }
      );

      if (!response.ok) {
        throw new Error("Answer save failed");
      }

      setAnswers(newAnswers);
      refreshLiveFlags();

      await nextQuestion(newAnswers);
    } catch (error) {
      console.error(error);
      alert("Could not save the answer.");
    } finally {
      setLoading(false);
    }
  }

  function voiceInput() {
  const Recognition =
    window.SpeechRecognition ||
    window.webkitSpeechRecognition;

  if (!Recognition) {
    alert("Please use Google Chrome for voice input.");
    return;
  }

  const recognition = new Recognition();

  recognition.lang = speechCode();
  recognition.interimResults = false;
  recognition.continuous = false;

  recognition.onstart = () => {
    setListening(true);
  };

  recognition.onresult = (event) => {
    const text = event.results[0][0].transcript.trim();

    if (!text) {
      return;
    }

    // -----------------------------------------
    // CHIEF COMPLAINT
    // -----------------------------------------
    if (!complaint.trim()) {
      setComplaint(text);
      return;
    }

    // -----------------------------------------
    // ADAPTIVE INTERVIEW ANSWER
    // -----------------------------------------
    setAnswer((currentAnswer) => {
      if (!currentAnswer.trim()) {
        return text;
      }

      return `${currentAnswer.trim()} ${text}`;
    });
  };

  recognition.onerror = (event) => {
    console.error("Voice recognition error:", event.error);

    setListening(false);

    if (event.error === "not-allowed") {
      alert(
        "Microphone permission was denied. Please allow microphone access in Google Chrome."
      );
    } else if (event.error === "no-speech") {
      alert("No speech was detected. Please try speaking again.");
    }
  };

  recognition.onend = () => {
    setListening(false);
  };

  try {
    recognition.start();
  } catch (error) {
    console.error("Could not start voice recognition:", error);
    setListening(false);
  }
}

function recordVoiceInput(setter) {
  const Recognition =
    window.SpeechRecognition ||
    window.webkitSpeechRecognition;

  if (!Recognition) {
    alert("Please use Google Chrome for voice input.");
    return;
  }

  const recognition = new Recognition();

  recognition.lang = speechCode();
  recognition.interimResults = false;
  recognition.continuous = false;

  recognition.onstart = () => {
    setListening(true);
  };

  recognition.onresult = (event) => {
    const text = event.results[0][0].transcript.trim();

    if (!text) {
      return;
    }

    setter((currentValue) => {
      if (!currentValue.trim()) {
        return text;
      }

      return `${currentValue.trim()} ${text}`;
    });
  };

  recognition.onerror = (event) => {
    console.error(
      "Clinical record voice error:",
      event.error
    );

    setListening(false);

    if (event.error === "not-allowed") {
      alert(
        "Microphone permission was denied. Please allow microphone access in Google Chrome."
      );
    } else if (event.error === "no-speech") {
      alert(
        "No speech was detected. Please try speaking again."
      );
    }
  };

  recognition.onend = () => {
    setListening(false);
  };

  try {
    recognition.start();
  } catch (error) {
    console.error(
      "Could not start clinical record voice recognition:",
      error
    );

    setListening(false);
  }
}



  async function handlePatientLogin(user) {
  const patientId = user.patientId?.trim();

  if (!patientId) {
    alert("Patient ID is missing.");
    return;
  }

  try {
    const authResponse = await apiFetch(`${API}/api/v1/auth/demo-login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: "patient", identifier: patientId, pin: user.pin || null }),
    });
    if (!authResponse.ok) {
      const failure = await authResponse.json().catch(() => ({}));
      throw new Error(failure.detail || "Patient demo sign-in failed.");
    }
    const authData = await authResponse.json();
    saveSession(authData.access_token, authData.identity);
    setPatientUser(user);
    setName(user.name || "");
    setLoadingPatientRecord(true);

    const response = await apiFetch(
      `${API}/api/v1/patients/${encodeURIComponent(patientId)}`
    );

    if (response.ok) {
      // Existing clinical record found
      const data = await response.json();


      setPatientRecord(data);

      const identity = data.identity || {};

      if (identity.name) {
        setName(identity.name);
      }

      if (identity.age !== null && identity.age !== undefined) {
        setAge(String(identity.age));
      }

      if (identity.sex) {
        setSex(identity.sex);
      }
    } else if (response.status === 404) {
      // No record exists yet, so create a new one

      const createResponse = await apiFetch(
        `${API}/api/v1/patients/${encodeURIComponent(patientId)}`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            name: user.name || null,
            age: null,
            sex: null,
          }),
        }
      );

      if (!createResponse.ok) {
        throw new Error(
          "Could not create patient clinical record."
        );
      }

      const newRecord = await createResponse.json();


      setPatientRecord(newRecord);
    } else {
      throw new Error(
        "Could not load patient clinical record."
      );
    }

    await loadPatientAccessRequests(patientId);
    await loadPatientHistoryIntakes(patientId);
    setScreen("patientGeneralConsent");
  } catch (error) {
    console.error(
      "Patient clinical record error:",
      error
    );

    alert(error.message || "Could not load the patient clinical record. Please try again.");
  } finally {
    setLoadingPatientRecord(false);
  }
}

async function savePatientProfile() {
  const patientId = patientUser?.patientId?.trim();
  const trimmedName = name.trim();
  const numericAge = Number(age);

  if (!patientId) {
    alert("Patient ID is missing. Please log in again.");
    return;
  }

  if (!trimmedName) {
    alert("Please enter your full name.");
    return;
  }

  if (
    age === "" ||
    !Number.isInteger(numericAge) ||
    numericAge < 0 ||
    numericAge > 150
  ) {
    alert("Please enter a valid age.");
    return;
  }

  if (!sex) {
    alert("Please select your sex.");
    return;
  }

  try {
    setLoading(true);

    const response = await apiFetch(
      `${API}/api/v1/patients/${encodeURIComponent(patientId)}/identity`,
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          name: trimmedName,
          age: numericAge,
          sex,
        }),
      }
    );

    if (!response.ok) {
      throw new Error("Could not save your patient information.");
    }

    const updatedRecord = await response.json();

    setPatientRecord(updatedRecord);
    setName(trimmedName);
    setAge(String(numericAge));

    setLoginIntent("");
    setScreen("patientPortal");
  } catch (error) {
    console.error("Patient profile save error:", error);
    alert(error.message || "Could not save your profile.");
  } finally {
    setLoading(false);
  }
}

async function saveMedicalHistory() {
  const patientId = patientUser?.patientId?.trim();

  if (!patientId) {
    alert("Patient ID is missing.");
    return;
  }

  if (!medicalHistoryInput.trim()) {
    alert("Please enter your medical history first.");
    return;
  }

  try {
    setRecordSaving(true);

    const response = await apiFetch(
      `${API}/api/v1/patients/${encodeURIComponent(
        patientId
      )}/medical-history`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          text: medicalHistoryInput.trim(),
        }),
      }
    );

    if (!response.ok) {
      throw new Error(
        "Could not save medical history."
      );
    }

    const updatedRecord = await response.json();


    setPatientRecord(updatedRecord);
    setMedicalHistoryInput("");
  } catch (error) {
    console.error(
      "Medical history error:",
      error
    );

    alert(
      "Could not save medical history. Please try again."
    );
  } finally {
    setRecordSaving(false);
  }
}

async function saveSurgeryHistory() {
  const patientId = patientUser?.patientId?.trim();

  if (!patientId) {
    alert("Patient ID is missing.");
    return;
  }

  if (!surgeryHistoryInput.trim()) {
    alert("Please enter your surgery history first.");
    return;
  }

  try {
    setRecordSaving(true);

    const response = await apiFetch(
      `${API}/api/v1/patients/${encodeURIComponent(
        patientId
      )}/surgery-history`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          text: surgeryHistoryInput.trim(),
        }),
      }
    );

    if (!response.ok) {
      throw new Error(
        "Could not save surgery history."
      );
    }

    const updatedRecord = await response.json();


    setPatientRecord(updatedRecord);
    setSurgeryHistoryInput("");
  } catch (error) {
    console.error(
      "Surgery history error:",
      error
    );

    alert(
      "Could not save surgery history. Please try again."
    );
  } finally {
    setRecordSaving(false);
  }
}

async function saveMedication() {
  const patientId = patientUser?.patientId?.trim();

  if (!patientId) {
    alert("Patient ID is missing.");
    return;
  }

  if (!medicationInput.trim()) {
    alert("Please enter a medication first.");
    return;
  }

  try {
    setRecordSaving(true);

    const response = await apiFetch(
      `${API}/api/v1/patients/${encodeURIComponent(
        patientId
      )}/medications`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          text: medicationInput.trim(),
        }),
      }
    );

    if (!response.ok) {
      throw new Error("Could not save medication.");
    }

    const updatedRecord = await response.json();


    setPatientRecord(updatedRecord);
    setMedicationInput("");
  } catch (error) {
    console.error(
      "Medication error:",
      error
    );

    alert(
      "Could not save medication. Please try again."
    );
  } finally {
    setRecordSaving(false);
  }
}

async function saveAllergy() {
  const patientId = patientUser?.patientId?.trim();

  if (!patientId) {
    alert("Patient ID is missing.");
    return;
  }

  if (!allergyInput.trim()) {
    alert("Please enter an allergy first.");
    return;
  }

  try {
    setRecordSaving(true);

    const response = await apiFetch(
      `${API}/api/v1/patients/${encodeURIComponent(
        patientId
      )}/allergies`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          text: allergyInput.trim(),
        }),
      }
    );

    if (!response.ok) {
      throw new Error("Could not save allergy.");
    }

    const updatedRecord = await response.json();


    setPatientRecord(updatedRecord);
    setAllergyInput("");
  } catch (error) {
    console.error(
      "Allergy error:",
      error
    );

    alert(
      "Could not save allergy. Please try again."
    );
  } finally {
    setRecordSaving(false);
  }
}
  async function loadPatientHistoryIntakes(patientId = patientUser?.patientId) {
    const normalizedPatientId = patientId?.trim();
    if (!normalizedPatientId) return [];
    try {
      const response = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(normalizedPatientId)}/history-intakes`);
      if (!response.ok) throw new Error("Could not load completed history intakes.");
      const data = await response.json();
      const intakes = data.history_intakes || [];
      setPatientHistoryIntakes(intakes);
      const latestPending = intakes.find((item) => item.status === "history_completed");
      setCompletedHistorySessionId(latestPending?.intake_id || "");
      return intakes;
    } catch (error) {
      console.error("Completed history loading error:", error);
      setPatientHistoryIntakes([]);
      return [];
    }
  }

  function chooseHistoryForOpd(intake) {
    setCompletedHistorySessionId(intake.intake_id);
    setSessionId(intake.intake_id);
    setComplaint(intake.chief_complaint || "");
    setAnswers(intake.answers || {});
    setName(intake.patient_snapshot?.name || name);
    if (intake.patient_snapshot?.age !== undefined && intake.patient_snapshot?.age !== null) setAge(String(intake.patient_snapshot.age));
    setSex(intake.patient_snapshot?.sex || sex);
    setCompleted(true);
    setOpdSubmissionMessage("");
    setScreen("opdReview");
  }

  async function loadPatientAccessRequests(patientId = patientUser?.patientId) {
    const normalizedPatientId = patientId?.trim();
    if (!normalizedPatientId) return;
    try {
      setLoadingAccessRequests(true);
      const response = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(normalizedPatientId)}/access-requests`);
      if (!response.ok) throw new Error("Could not load history access requests.");
      const data = await response.json();
      setPatientAccessRequests(data.requests || []);
    } catch (error) {
      console.error("History access request loading error:", error);
      setPatientAccessRequests([]);
    } finally {
      setLoadingAccessRequests(false);
    }
  }

  async function reloadPatientRecord() {
    const patientId = patientUser?.patientId?.trim();
    if (!patientId) return;
    try {
      const response = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(patientId)}`);
      if (response.ok) setPatientRecord(await response.json());
    } catch (error) {
      console.error("Could not refresh the patient record:", error);
    }
  }

  async function uploadMedicalDocument() {
    const patientId = patientUser?.patientId?.trim();
    if (!patientId) {
      setDocumentUploadError("Please sign in to your patient account first.");
      return;
    }
    if (!selectedDocumentFile) {
      setDocumentUploadError("Choose a PDF, PNG, JPG or JPEG file first.");
      return;
    }
    if (selectedDocumentFile.size > 10 * 1024 * 1024) {
      setDocumentUploadError("The maximum file size is 10 MB.");
      return;
    }
    const formData = new FormData();
    formData.append("file", selectedDocumentFile);
    formData.append("document_type", selectedDocumentType);
    formData.append("language", language || "English");
    try {
      setUploadingDocument(true);
      setDocumentUploadError("");
      const response = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(patientId)}/documents`, {
        method: "POST",
        body: formData,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.detail || "The document could not be uploaded.");
      }
      const recordResponse = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(patientId)}`);
      if (!recordResponse.ok) throw new Error("The document was uploaded, but the record could not be refreshed.");
      const record = await recordResponse.json();
      setPatientRecord(record);
      setSelectedDocumentFile(null);
      const fileInput = document.getElementById("patient-medical-document");
      if (fileInput) fileInput.value = "";
      if (data.document?.ocr_status === "failed") {
        setDocumentUploadError("The document was saved, but OCR could not read it. Check that Tesseract and, for PDFs, Poppler are installed and configured.");
      }
    } catch (error) {
      console.error("Medical document upload error:", error);
      setDocumentUploadError(error.message || "Could not upload the document. Please try again.");
    } finally {
      setUploadingDocument(false);
    }
  }

  async function confirmPatientDocument(documentId) {
    const patientId = patientUser?.patientId?.trim();
    const document = patientRecord?.documents?.find((item) => item.document_id === documentId);
    const reviewText = documentReviewTexts[documentId] ?? document?.patient_review_text ?? document?.ocr_text ?? "";
    if (!patientId || !documentId) return;
    try {
      setConfirmingDocumentId(documentId);
      const response = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(patientId)}/documents/${encodeURIComponent(documentId)}/patient-review`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ review_text: reviewText, confirmed: true }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "Could not save your document review.");
      const recordResponse = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(patientId)}`);
      if (!recordResponse.ok) throw new Error("Your review was saved, but the document list could not be refreshed.");
      setPatientRecord(await recordResponse.json());
    } catch (error) {
      alert(error.message || "Could not confirm this document.");
    } finally {
      setConfirmingDocumentId("");
    }
  }






  async function handleDoctorLogin(user) {
    try {
      const authResponse = await apiFetch(`${API}/api/v1/auth/demo-login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role: "doctor", identifier: user.doctorId, pin: user.pin || null }),
      });
      const authData = await authResponse.json().catch(() => ({}));
      if (!authResponse.ok) throw new Error(authData.detail || "Doctor demo sign-in failed.");
      saveSession(authData.access_token, authData.identity);
      setDoctorUser({ ...user, doctorId: authData.identity.subject });
      setScreen("doctorDashboard");
    } catch (error) {
      alert(error.message || "Doctor sign-in failed.");
    }
  }

  function handleAdminLogin(identity) {
    setAdminUser(identity);
    setScreen("adminPortal");
  }





  function logout() {
    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    const token = getAccessToken();
    if (token) {
      window.fetch(`${API}/api/v1/auth/logout`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      }).catch(() => {});
    }
    clearSession();

    setAdminUser(null);
    setLiveFlags([]);
    setName("");
    setAge("");
    setSex("");
    setPatientUser(null);
    setDoctorUser(null);
    setPatientRecord(null);
    setHistorySummary(null);
    setHistoryAccessRequest(null);
    setHistoryAccessStatus(null);
    setPatientAccessRequests([]);
    setPatientHistoryIntakes([]);
    setCompletedHistorySessionId("");
    setOpdSubmittedSessionId("");
    setSelectedCase(null);

    setScreen("language");
  }

  /* =========================
     LANGUAGE SCREEN
  ========================= */

  if (screen === "language") {
    return (
      <LanguageScreen
        setLanguage={setLanguage}
        setScreen={setScreen}
      />
    );
  }

  /* =========================
     WELCOME / ROLE SELECTION
  ========================= */

  if (screen === "welcome") {
    return (
      <WelcomeScreen
        language={language}
        setLoginIntent={setLoginIntent}
        setScreen={setScreen}
      />
    );
  }

  /* =========================
     PATIENT LOGIN
  ========================= */

  if (screen === "patientLogin") {
    return (
      <PatientLogin
        onLogin={handlePatientLogin}
        onBack={() => setScreen("welcome")}
      />
    );
  }

  /* =========================
     DOCTOR LOGIN
  ========================= */

  if (screen === "doctorLogin") {
    return (
      <DoctorLogin
        onLogin={handleDoctorLogin}
        onBack={() => setScreen("welcome")}
      />
    );
  }

  /* =========================
     PATIENT PORTAL
  ========================= */

 if (screen === "patientPortal") {
    return (
      <PatientPortalScreen
        allergyInput={allergyInput}
        chooseHistoryForOpd={chooseHistoryForOpd}
        completedHistorySessionId={completedHistorySessionId}
        confirmPatientDocument={confirmPatientDocument}
        confirmingDocumentId={confirmingDocumentId}
        documentReviewTexts={documentReviewTexts}
        documentUploadError={documentUploadError}
        language={language}
        listening={listening}
        loadingPatientRecord={loadingPatientRecord}
        logout={logout}
        onRecordChanged={reloadPatientRecord}
        medicalHistoryInput={medicalHistoryInput}
        medicationInput={medicationInput}
        opdSubmittedSessionId={opdSubmittedSessionId}
        patientHistoryIntakes={patientHistoryIntakes}
        patientRecord={patientRecord}
        patientUser={patientUser}
        recordSaving={recordSaving}
        recordVoiceInput={recordVoiceInput}
        saveAllergy={saveAllergy}
        saveMedicalHistory={saveMedicalHistory}
        saveMedication={saveMedication}
        saveSurgeryHistory={saveSurgeryHistory}
        selectedDocumentFile={selectedDocumentFile}
        selectedDocumentType={selectedDocumentType}
        setAllergyInput={setAllergyInput}
        setDocumentReviewTexts={setDocumentReviewTexts}
        setDocumentUploadError={setDocumentUploadError}
        setMedicalHistoryInput={setMedicalHistoryInput}
        setMedicationInput={setMedicationInput}
        setOpdSubmissionMessage={setOpdSubmissionMessage}
        setScreen={setScreen}
        setSelectedDocumentFile={setSelectedDocumentFile}
        setSelectedDocumentType={setSelectedDocumentType}
        setSurgeryHistoryInput={setSurgeryHistoryInput}
        surgeryHistoryInput={surgeryHistoryInput}
        uploadMedicalDocument={uploadMedicalDocument}
        uploadingDocument={uploadingDocument}
      />
    );
  }

  /* =========================
     CONSENT
  ========================= */

  if (screen === "consent") {
    return (
      <ConsentScreen
        createSession={createSession}
        loading={loading}
        setScreen={setScreen}
      />
    );
  }

  if (screen === "patientGeneralConsent") {
  return (
    <PatientConsentScreen
      setScreen={setScreen}
    />
  );
}

  /* =========================
     PATIENT INFORMATION
  ========================= */

  if (screen === "patient") {
    return (
      <PatientDetailsScreen
        age={age}
        name={name}
        sessionId={sessionId}
        setAge={setAge}
        setName={setName}
        setSex={setSex}
        sex={sex}
        startInterview={startInterview}
        savePatientProfile={savePatientProfile}
        loading={loading}
      />
    );
  }

  /* =========================
     INTERVIEW
  ========================= */

  if (screen === "interview") {
    return (
      <InterviewScreen
        language={language}
        liveFlags={liveFlags}
        skippable={skippable}
        answer={answer}
        checkingRedFlags={checkingRedFlags}
        complaint={complaint}
        completed={completed}
        firstQuestion={firstQuestion}
        listening={listening}
        loading={loading}
        question={question}
        setAnswer={setAnswer}
        setComplaint={setComplaint}
        setOpdSubmissionMessage={setOpdSubmissionMessage}
        setScreen={setScreen}
        speaking={speaking}
        submitAnswer={submitAnswer}
        submitComplaint={submitComplaint}
        voiceInput={voiceInput}
      />
    );
  }

  /* =========================
     PATIENT-CONTROLLED INSTANT OPD SUBMISSION
  ========================= */

  /* =========================
     MY MEDICAL HISTORY (saved health profile; never creates a consultation)
  ========================= */

  if (screen === "medicalProfile") {
    return (
      <MedicalProfileScreen
        language={language}
        patientRecord={patientRecord}
        patientUser={patientUser}
        setScreen={setScreen}
      />
    );
  }

  if (screen === "opdReview") {
    return (
      <InstantOpdScreen
        intakeId={completedHistorySessionId || ""}
        language={language}
        onSubmitted={(intakeId) => {
          setOpdSubmittedSessionId(intakeId);
          loadPatientHistoryIntakes(patientUser?.patientId);
        }}
        patientUser={patientUser}
        setScreen={setScreen}
      />
    );
  }

  /* =========================
     DOCTOR PORTAL
  ========================= */

  if (screen === "doctorDashboard" || screen === "doctorCaseReview") {
    return <DoctorWorkspaceScreen doctorUser={doctorUser} logout={logout} />;
  }

  /* =========================
     ADMINISTRATIVE PORTAL
  ========================= */

  if (screen === "adminLogin") {
    return <AdminLogin onLogin={handleAdminLogin} onBack={() => setScreen("welcome")} />;
  }

  if (screen === "adminPortal") {
    return <AdminPortalScreen adminUser={adminUser} logout={logout} />;
  }

  return null;
}

export default App;

