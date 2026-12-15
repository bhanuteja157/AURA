/**
 * Web Speech API wrapper (SpeechRecognition + SpeechSynthesis) for
 * English, Hindi, Kannada, and Telugu, subject to browser voice/API support.
 */

import { SUPPORTED_LANGUAGES } from "../config/apiConfig";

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

export function startSpeechRecognition({ languageCode, onTranscript, onError, onEnd }) {
  if (typeof window === "undefined") return null;
  const RecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!RecognitionCtor) {
    onError?.("Speech recognition is not supported in this browser. You can type below anytime.");
    return null;
  }

  const langMeta = SUPPORTED_LANGUAGES.find((l) => l.code === languageCode) || SUPPORTED_LANGUAGES[0];
  const recognition = new RecognitionCtor();
  recognition.lang = langMeta.speechLocale;
  recognition.interimResults = true;
  recognition.continuous = false;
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
    const friendly =
      code === "not-allowed"
        ? "Microphone permission was denied. Please allow mic access or continue via text."
        : code === "no-speech"
          ? "No speech detected. Feel free to try again or type your thoughts."
          : `Voice input notice (${code}). Text input remains ready.`;
    onError?.(friendly);
  };

  recognition.onend = () => {
    onEnd?.();
  };

  try {
    recognition.start();
    return recognition;
  } catch (err) {
    onError?.(err?.message || "Could not start microphone.");
    return null;
  }
}

export function speakText(text, languageCode = "en", { onStart, onEnd } = {}) {
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text?.trim()) {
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

  utterance.onstart = () => onStart?.();
  utterance.onend = () => onEnd?.();
  utterance.onerror = () => onEnd?.();

  window.speechSynthesis.speak(utterance);
  return true;
}

export function stopSpeaking() {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}
