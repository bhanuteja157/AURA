/**
 * Voice-first speech engine for AURA (en-IN, hi-IN, kn-IN, te-IN, ta-IN):
 * - Reactive browser voice discovery via `voiceschanged`
 * - Strict language/locale matching (never speaks Kannada/Telugu/Tamil/Hindi in an English voice)
 * - Local Web Speech Synthesis when supported, consent-gated Gemini TTS fallback when unavailable
 * - Anti-self-echo guard, instant interrupt/cancellation, and barge-in safety
 */

import { SUPPORTED_LANGUAGES } from "../config/apiConfig";

let lastSpokenRecord = { text: "", endedAt: 0, isSpeaking: false };
let activeAudioEl = null;
let activeAudioUrl = null;
let playbackGeneration = 0;

const LANGUAGE_VOICE_NAME_HINTS = {
  en: /\b(india|indian|heera|ravi|neerja|prabhat|aditi|raveena|kajal|aria|samantha|google\s+uk|google\s+us)\b/i,
  hi: /\b(hindi|hin|lekha|kalpana|hemant|swara|madhur)\b|हिन्दी/i,
  kn: /\b(kannada|kan|sapna|gagan)\b|ಕನ್ನಡ/i,
  te: /\b(telugu|tel|chitra|shruti|mohan)\b|తెలుగు/i,
  ta: /\b(tamil|tam|valluvar|pallavi)\b|தமிழ்/i,
};

function normalizeLangTag(tag) {
  return String(tag || "").trim().replace(/_/g, "-").toLowerCase();
}

export function selectVoiceForLanguage(voices, languageCode = "en") {
  const list = Array.isArray(voices) ? voices : [];
  if (list.length === 0) return null;

  const langMeta = SUPPORTED_LANGUAGES.find((l) => l.code === languageCode) || SUPPORTED_LANGUAGES[0];
  const targetLocale = normalizeLangTag(langMeta.speechLocale);
  const shortCode = normalizeLangTag(langMeta.code);
  const nameHint = LANGUAGE_VOICE_NAME_HINTS[shortCode];

  // 1. Exact regional locale match (en-in, hi-in, kn-in, te-in, ta-in)
  const exactLocale = list.find((v) => normalizeLangTag(v.lang) === targetLocale);
  if (exactLocale) return exactLocale;

  // 2. Same primary language subtag (e.g. hi, hi-*, kn-*, te-*, ta-*)
  if (shortCode === "en") {
    const indianEnglish = list.find(
      (v) => normalizeLangTag(v.lang).startsWith("en") && nameHint?.test(v.name || "")
    );
    if (indianEnglish) return indianEnglish;
    const anyEnglish = list.find(
      (v) => normalizeLangTag(v.lang) === "en" || normalizeLangTag(v.lang).startsWith("en-")
    );
    return anyEnglish || null;
  }

  const sameLang = list.find((v) => {
    const norm = normalizeLangTag(v.lang);
    return norm === shortCode || norm.startsWith(`${shortCode}-`);
  });
  if (sameLang) return sameLang;

  // 3. Name-based regional match when browser leaves lang partial/generic (never accept en-* voices)
  const byHint = list.find((v) => {
    const norm = normalizeLangTag(v.lang);
    if (norm.startsWith("en-")) return false;
    return Boolean(nameHint?.test(v.name || ""));
  });
  return byHint || null;
}

export function getSpeechCapabilities() {
  if (typeof window === "undefined") {
    return { recognitionSupported: false, synthesisSupported: false, voicesLoaded: false, voicesByLang: {} };
  }
  const RecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  const synthesisSupported =
    "speechSynthesis" in window && typeof window.SpeechSynthesisUtterance === "function";
  const voices = synthesisSupported ? window.speechSynthesis.getVoices() || [] : [];

  const voicesByLang = {};
  for (const lang of SUPPORTED_LANGUAGES) {
    const matched = selectVoiceForLanguage(voices, lang.code);
    voicesByLang[lang.code] = {
      ttsVoiceAvailable: Boolean(matched),
      voiceName: matched?.name || null,
      voiceLang: matched?.lang || null,
      exactLocaleMatch: matched ? normalizeLangTag(matched.lang) === normalizeLangTag(lang.speechLocale) : false,
      sttSupported: Boolean(RecognitionCtor),
    };
  }

  return {
    recognitionSupported: Boolean(RecognitionCtor),
    synthesisSupported,
    voicesLoaded: voices.length > 0,
    voicesByLang,
  };
}

/**
 * Subscribe to browser `voiceschanged` so components re-evaluate regional TTS availability
 * cleanly once Chromium/Edge loads OS/remote voices asynchronously.
 */
export function subscribeVoicesChanged(onVoicesUpdated) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    return () => {};
  }
  const synth = window.speechSynthesis;
  const notify = () => {
    onVoicesUpdated?.(getSpeechCapabilities());
  };

  // Trigger Chrome's asynchronous voice loading immediately if supported.
  try {
    synth.getVoices();
  } catch {
    // ignore browser quirks
  }

  if (typeof synth.addEventListener === "function") {
    synth.addEventListener("voiceschanged", notify);
    return () => {
      try {
        synth.removeEventListener("voiceschanged", notify);
      } catch {
        // ignore
      }
    };
  }

  const prevHandler = synth.onvoiceschanged;
  synth.onvoiceschanged = (...args) => {
    if (typeof prevHandler === "function") prevHandler(...args);
    notify();
  };
  return () => {
    if (synth.onvoiceschanged) {
      synth.onvoiceschanged = prevHandler || null;
    }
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
 * Prevent AURA from treating its own spoken output as a patient command.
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
    onError?.("Speech recognition is not supported in this browser. Text input remains ready.");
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
          ? "No speech detected yet — tap or speak again anytime."
          : code === "language-not-supported"
            ? `${langMeta.label} (${langMeta.speechLocale}) speech recognition isn't available in this browser — you can type naturally below.`
            : `Voice input notice (${code}). Text input remains ready.`;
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

function cleanupAudioElement() {
  if (activeAudioEl) {
    try {
      activeAudioEl.onended = null;
      activeAudioEl.onerror = null;
      activeAudioEl.pause();
      activeAudioEl.src = "";
    } catch {
      // ignore audio cleanup failures
    }
    activeAudioEl = null;
  }
  if (activeAudioUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
    try {
      URL.revokeObjectURL(activeAudioUrl);
    } catch {
      // ignore
    }
    activeAudioUrl = null;
  }
}

function playBase64Audio({ base64Data, mimeType = "audio/wav", text, genId, onStart, onEnd, onError }) {
  if (typeof Audio === "undefined" || !base64Data) {
    onError?.("Browser audio playback is unavailable.");
    return false;
  }
  cleanupAudioElement();
  if (genId !== playbackGeneration) return false;

  let src = `data:${mimeType};base64,${base64Data}`;
  if (typeof atob === "function" && typeof Blob === "function" && typeof URL?.createObjectURL === "function") {
    try {
      const binary = atob(base64Data);
      const bytes = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i += 1) {
        bytes[i] = binary.charCodeAt(i);
      }
      const blob = new Blob([bytes], { type: mimeType });
      activeAudioUrl = URL.createObjectURL(blob);
      src = activeAudioUrl;
    } catch {
      // fallback to data URI above
    }
  }

  const audio = new Audio(src);
  activeAudioEl = audio;
  let finished = false;
  const finish = () => {
    if (finished) return;
    finished = true;
    cleanupAudioElement();
    lastSpokenRecord = { text, endedAt: Date.now(), isSpeaking: false };
    onEnd?.();
  };

  lastSpokenRecord = { text, endedAt: 0, isSpeaking: true };
  audio.onended = finish;
  audio.onerror = () => {
    if (finished) return;
    onError?.("Could not play cloud audio response.");
    finish();
  };

  onStart?.({ mode: "gemini_tts" });
  const playPromise = audio.play();
  if (playPromise && typeof playPromise.catch === "function") {
    playPromise.catch((err) => {
      if (finished) return;
      onError?.(
        err?.name === "NotAllowedError"
          ? "Tap Listen or Speak to allow browser audio playback."
          : `Audio playback paused (${err?.message || "playback blocked"}).`
      );
      finish();
    });
  }
  return true;
}

/**
 * Local synchronous Web Speech wrapper. Strictly refuses incompatible language voices
 * so Kannada/Telugu/Tamil/Hindi text never gets mispronounced by an English voice.
 */
export function speakText(text, languageCode = "en", { onStart, onEnd, onError } = {}) {
  playbackGeneration += 1;
  cleanupAudioElement();

  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text?.trim()) {
    lastSpokenRecord = { ...lastSpokenRecord, isSpeaking: false, endedAt: Date.now() };
    onEnd?.();
    return false;
  }

  const langMeta = SUPPORTED_LANGUAGES.find((l) => l.code === languageCode) || SUPPORTED_LANGUAGES[0];
  const voices = window.speechSynthesis.getVoices() || [];
  const preferred = selectVoiceForLanguage(voices, languageCode);

  if (!preferred) {
    lastSpokenRecord = { ...lastSpokenRecord, isSpeaking: false, endedAt: Date.now() };
    onError?.(`No ${langMeta.label} (${langMeta.speechLocale}) browser voice is available.`);
    onEnd?.();
    return false;
  }

  window.speechSynthesis.cancel();
  const utterance = new window.SpeechSynthesisUtterance(text);
  utterance.lang = preferred.lang || langMeta.speechLocale;
  utterance.voice = preferred;
  utterance.rate = 0.96;
  utterance.pitch = 1.0;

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
    onStart?.({ mode: "browser_tts", voiceName: preferred.name });
  };
  utterance.onend = markFinished;
  utterance.onerror = (evt) => {
    onError?.(`Browser speech error (${evt?.error || "playback failed"}).`);
    markFinished();
  };

  try {
    onStart?.({ mode: "browser_tts", voiceName: preferred.name });
    window.speechSynthesis.speak(utterance);
  } catch {
    onError?.("Browser speech synthesis threw an unexpected error.");
    markFinished();
    return false;
  }
  return true;
}

/**
 * Full voice playback orchestrator:
 * 1) Uses matching local browser voice when present (`en-IN`, `hi-IN`, `kn-IN`, `te-IN`, `ta-IN`).
 * 2) When local voice is missing for that language, uses consent-gated Gemini 3.8 TTS (`/api/ai/tts`).
 * 3) Never silently fails or substitutes a wrong-language voice.
 */
export async function speakWithFallback({
  text,
  languageCode = "en",
  sessionId = null,
  cloudConsentGranted = false,
  synthesizeCloudTts = null,
  onStart,
  onEnd,
  onNeedsCloudVoiceConsent,
  onStatusNotice,
}) {
  const trimmed = String(text || "").trim();
  if (!trimmed) {
    onEnd?.();
    return { spoken: false, mode: "none" };
  }

  playbackGeneration += 1;
  const genId = playbackGeneration;
  const langMeta = SUPPORTED_LANGUAGES.find((l) => l.code === languageCode) || SUPPORTED_LANGUAGES[0];

  const synthSupported =
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    typeof window.SpeechSynthesisUtterance === "function";
  const voices = synthSupported ? window.speechSynthesis.getVoices() || [] : [];
  const preferred = selectVoiceForLanguage(voices, languageCode);

  if (synthSupported && preferred) {
    cleanupAudioElement();
    window.speechSynthesis.cancel();
    const utterance = new window.SpeechSynthesisUtterance(trimmed);
    utterance.lang = preferred.lang || langMeta.speechLocale;
    utterance.voice = preferred;
    utterance.rate = 0.96;
    utterance.pitch = 1.0;

    let finished = false;
    const markFinished = () => {
      if (finished) return;
      finished = true;
      lastSpokenRecord = { text: trimmed, endedAt: Date.now(), isSpeaking: false };
      onEnd?.();
    };

    lastSpokenRecord = { text: trimmed, endedAt: 0, isSpeaking: true };
    utterance.onstart = () => {
      lastSpokenRecord = { text: trimmed, endedAt: 0, isSpeaking: true };
      onStart?.({ mode: "browser_tts", voiceName: preferred.name });
    };
    utterance.onend = markFinished;
    utterance.onerror = () => {
      if (finished) return;
      finished = true;
      lastSpokenRecord = { text: trimmed, endedAt: Date.now(), isSpeaking: false };
      onStatusNotice?.(`Browser speech engine could not speak ${langMeta.label}; switching check...`);
      onEnd?.();
    };

    try {
      onStart?.({ mode: "browser_tts", voiceName: preferred.name });
      window.speechSynthesis.speak(utterance);
      return { spoken: true, mode: "browser_tts", voiceName: preferred.name };
    } catch {
      // fall through to cloud fallback below
    }
  }

  // No compatible browser voice available for this regional language.
  if (typeof synthesizeCloudTts !== "function") {
    const msg = `No native ${langMeta.label} (${langMeta.speechLocale}) browser voice is installed and AI voice fallback is offline.`;
    onStatusNotice?.(msg);
    onEnd?.();
    return { spoken: false, mode: "unavailable", reason: "no_voice_and_offline" };
  }

  if (!cloudConsentGranted) {
    const msg = `Your browser does not include a ${langMeta.label} (${langMeta.speechLocale}) voice. Allow Gemini Cloud Voice below to hear responses spoken naturally in ${langMeta.nativeLabel}.`;
    onStatusNotice?.(msg);
    onNeedsCloudVoiceConsent?.({ text: trimmed, languageCode, langMeta });
    onEnd?.();
    return { spoken: false, mode: "consent_required", reason: "informed_consent_required" };
  }

  try {
    const ttsRes = await synthesizeCloudTts({
      sessionId,
      text: trimmed,
      language: languageCode,
      cloudConsent: true,
    });
    if (genId !== playbackGeneration) {
      return { spoken: false, mode: "cancelled" };
    }
    if (ttsRes?.consent_required) {
      onNeedsCloudVoiceConsent?.({ text: trimmed, languageCode, langMeta });
      onStatusNotice?.(`Cloud voice requires informed consent before sending audio text to Gemini.`);
      onEnd?.();
      return { spoken: false, mode: "consent_required" };
    }
    if (ttsRes?.available && ttsRes?.audio_base64) {
      const started = playBase64Audio({
        base64Data: ttsRes.audio_base64,
        mimeType: ttsRes.mime_type || "audio/wav",
        text: trimmed,
        genId,
        onStart: () => onStart?.({ mode: "gemini_tts", model: ttsRes.model }),
        onEnd,
        onError: (errMsg) => onStatusNotice?.(errMsg),
      });
      return { spoken: started, mode: "gemini_tts", model: ttsRes.model };
    }
    const reason = ttsRes?.reason || "cloud_tts_unavailable";
    onStatusNotice?.(`Cloud speech for ${langMeta.label} is temporarily unavailable (${reason}). Response remains readable above.`);
    onEnd?.();
    return { spoken: false, mode: "unavailable", reason };
  } catch (err) {
    onStatusNotice?.(`Could not reach Gemini voice service (${err.message}).`);
    onEnd?.();
    return { spoken: false, mode: "error", reason: err.message };
  }
}

export function stopSpeaking() {
  playbackGeneration += 1;
  lastSpokenRecord = { ...lastSpokenRecord, isSpeaking: false, endedAt: Date.now() };
  cleanupAudioElement();
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore
    }
  }
}
