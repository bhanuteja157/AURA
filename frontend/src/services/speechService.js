/**
 * Voice-first Web Speech API wrapper (SpeechRecognition + SpeechSynthesis) for
 * English, Hindi, Kannada, Telugu, and Tamil with anti-echo/self-recognition guards.
 */

import { SUPPORTED_LANGUAGES } from "../config/apiConfig";

let lastSpokenRecord = { text: "", endedAt: 0, isSpeaking: false };

export function getSpeechCapabilities() {
  if (typeof window === "undefined") {
    return { recognitionSupported: false, synthesisSupported: false, voicesByLang: {} };
  }
  const RecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  const synthesisSupported = "speechSynthesis" in window && typeof window.SpeechSynthesisUtterance === "function";
  const voices = synthesisSupported ? window.speechSynthesis.getVoices() : [];

  const voicesByLang = {};
  for (const lang of SUPPORTED_LANGUAGES) {
    const matching = voices.filter(
      (v) => v.lang?.toLowerCase().startsWith(lang.code.toLowerCase())
    );
    voicesByLang[lang.code] = {
      ttsVoiceAvailable: matching.length > 0,
      voiceName: matching[0]?.name || null,
      sttSupported: Boolean(RecognitionCtor),
    };
  }

  return {
    recognitionSupported: Boolean(RecognitionCtor),
    synthesisSupported,
    voicesByLang,
  };
}

function normalizeForEchoCheck(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Prevent AURA from treating its own spoken TTS output as a patient command.
 */
export function isLikelySelfEcho(transcript, spokenText = lastSpokenRecord.text, nowMs = Date.now()) {
  const cleanTranscript = normalizeForEchoCheck(transcript);
  if (!cleanTranscript || cleanTranscript.length < 4) return false;

  if (lastSpokenRecord.isSpeaking) {
    return true;
  }

  const elapsedMs = nowMs - (lastSpokenRecord.endedAt || 0);
  if (elapsedMs > 3500) {
    return false;
  }

  const cleanSpoken = normalizeForEchoCheck(spokenText);
  if (!cleanSpoken) return false;

  if (cleanSpoken.includes(cleanTranscript) && cleanTranscript.split(" ").length >= 3) {
    return true;
  }

  const spokenWords = new Set(cleanSpoken.split(" ").filter((w) => w.length >= 2));
  const candidateWords = cleanTranscript.split(" ").filter((w) => w.length >= 2);
  if (candidateWords.length === 0) return false;

  let overlap = 0;
  for (const word of candidateWords) {
    if (spokenWords.has(word)) overlap += 1;
  }
  return overlap / candidateWords.length >= 0.75;
}

export function getLastSpokenSnapshot() {
  return { ...lastSpokenRecord };
}

export function startSpeechRecognition({ languageCode, onTranscript, onError, onEnd, continuous = false }) {
  if (typeof window === "undefined") return null;
  const RecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!RecognitionCtor) {
    onError?.("Speech recognition is not supported in this browser. Text input fallback remains ready.");
    return null;
  }

  const langMeta = SUPPORTED_LANGUAGES.find((l) => l.code === languageCode) || SUPPORTED_LANGUAGES[0];
  const recognition = new RecognitionCtor();
  recognition.lang = langMeta.speechLocale;
  recognition.interimResults = true;
  recognition.continuous = continuous;
  recognition.maxAlternatives = 1;

  recognition.onresult = (event) => {
    let interim = "";
    let finalText = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const transcript = event.results[i][0]?.transcript || "";
      if (event.results[i].isFinal) {
        finalText += transcript;
      } else {
        interim += transcript;
      }
    }
    onTranscript?.({ finalText: finalText.trim(), interimText: interim.trim() });
  };

  recognition.onerror = (event) => {
    const code = event?.error || "unknown";
    if (code === "aborted") {
      return;
    }
    const friendly =
      code === "not-allowed" || code === "service-not-allowed"
        ? "Microphone permission was denied. Allow mic access for voice mode or type below anytime."
        : code === "no-speech"
          ? "No speech detected yet — listening can resume anytime, or type below."
          : `Voice input notice (${code}). Text input fallback remains ready.`;
    onError?.(friendly, code);
  };

  recognition.onend = () => {
    onEnd?.();
  };

  try {
    recognition.start();
    return recognition;
  } catch (err) {
    onError?.(err?.message || "Could not start microphone.", "start-failed");
    return null;
  }
}

export function stopSpeechRecognition(recognition, { abort = true } = {}) {
  if (!recognition) return;
  try {
    if (abort && typeof recognition.abort === "function") {
      recognition.abort();
    } else if (typeof recognition.stop === "function") {
      recognition.stop();
    }
  } catch {
    // ignore already stopped instance
  }
}

export function speakText(text, languageCode = "en", { onStart, onEnd } = {}) {
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text?.trim()) {
    lastSpokenRecord = { ...lastSpokenRecord, isSpeaking: false, endedAt: Date.now() };
    onEnd?.();
    return false;
  }
  const langMeta = SUPPORTED_LANGUAGES.find((l) => l.code === languageCode) || SUPPORTED_LANGUAGES[0];
  window.speechSynthesis.cancel();

  const utterance = new window.SpeechSynthesisUtterance(text);
  utterance.lang = langMeta.speechLocale;
  utterance.rate = 0.96;
  utterance.pitch = 1.0;

  const voices = window.speechSynthesis.getVoices();
  const preferred =
    voices.find((v) => v.lang?.toLowerCase() === langMeta.speechLocale.toLowerCase()) ||
    voices.find((v) => v.lang?.toLowerCase().startsWith(langMeta.code.toLowerCase()));
  if (preferred) {
    utterance.voice = preferred;
  }

  let finished = false;
  const markFinished = () => {
    if (finished) return;
    finished = true;
    lastSpokenRecord = { text, endedAt: Date.now(), isSpeaking: false };
    onEnd?.();
  };

  lastSpokenRecord = { text, endedAt: 0, isSpeaking: true };
  utterance.onstart = () => {
    lastSpokenRecord = { text, endedAt: 0, isSpeaking: true };
    onStart?.();
  };
  utterance.onend = markFinished;
  utterance.onerror = markFinished;

  // Ensure callers receive onStart cleanly and recover if browser SpeechSynthesis hangs silently.
  try {
    onStart?.();
    window.speechSynthesis.speak(utterance);
  } catch {
    markFinished();
    return false;
  }
  return true;
}

export function stopSpeaking() {
  lastSpokenRecord = { ...lastSpokenRecord, isSpeaking: false, endedAt: Date.now() };
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}
