const SPEECH_CODES = {
  English: "en-IN",
  Hindi: "hi-IN",
  Marathi: "mr-IN",
  Tamil: "ta-IN",
  Telugu: "te-IN",
  Bengali: "bn-IN",
};

export function speechCodeFor(language) {
  return SPEECH_CODES[language] || "en-IN";
}
