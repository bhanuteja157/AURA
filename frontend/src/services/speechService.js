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

// Shared mutable metrics object read at 60 FPS inside Three.js useFrame without GC churn.
const audioMetrics = {
  level: 0,
  bass: 0,
  treble: 0,
  active: false,
  source: "idle", // "idle" | "mic" | "tts_audio" | "browser_tts"
};

let micAudioCtx = null;
let micMediaStream = null;
let micRafId = null;
let outAudioCtx = null;
let outRafId = null;
let synthRafId = null;

export function getAudioMetrics() {
  return audioMetrics;
}

export function pulseAudioMeter(intensity = 0.55, source = "mic") {
  const clamped = Math.max(0, Math.min(1, Number(intensity) || 0));
  audioMetrics.level = Math.max(audioMetrics.level, clamped);
  audioMetrics.bass = Math.max(audioMetrics.bass, clamped * 0.85);
  audioMetrics.treble = Math.max(audioMetrics.treble, clamped * 0.95);
  audioMetrics.active = clamped > 0.02;
  if (audioMetrics.active) {
    audioMetrics.source = source;
  }
}

function stopMicAudioMeter() {
  if (micRafId !== null && typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(micRafId);
    micRafId = null;
  }
  if (micMediaStream) {
    try {
      micMediaStream.getTracks().forEach((t) => t.stop());
    } catch {
      // ignore stream stop errors
    }
    micMediaStream = null;
  }
  if (micAudioCtx) {
    try {
      micAudioCtx.close();
    } catch {
      // ignore close errors
    }
    micAudioCtx = null;
  }
  if (audioMetrics.source === "mic") {
    audioMetrics.level = 0;
    audioMetrics.bass = 0;
    audioMetrics.treble = 0;
    audioMetrics.active = false;
    audioMetrics.source = "idle";
  }
}

function stopOutputMeters() {
  if (outRafId !== null && typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(outRafId);
    outRafId = null;
  }
  if (synthRafId !== null && typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(synthRafId);
    synthRafId = null;
  }
  if (outAudioCtx) {
    try {
      outAudioCtx.close();
    } catch {
      // ignore
    }
    outAudioCtx = null;
  }
  if (audioMetrics.source === "tts_audio" || audioMetrics.source === "browser_tts") {
    audioMetrics.level = 0;
    audioMetrics.bass = 0;
    audioMetrics.treble = 0;
    audioMetrics.active = false;
    audioMetrics.source = "idle";
  }
}

async function startMicAudioMeter() {
  if (
    typeof window === "undefined" ||
    typeof navigator === "undefined" ||
    !navigator.mediaDevices?.getUserMedia ||
    typeof requestAnimationFrame !== "function"
  ) {
    return;
  }
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return;

  stopMicAudioMeter();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    micMediaStream = stream;
    const ctx = new AudioCtx();
    micAudioCtx = ctx;
    if (ctx.state === "suspended" && typeof ctx.resume === "function") {
      await ctx.resume();
    }
    const sourceNode = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 128;
    analyser.smoothingTimeConstant = 0.72;
    sourceNode.connect(analyser);

    const bins = new Uint8Array(analyser.frequencyBinCount);
    const sample = () => {
      if (!micAudioCtx || micMediaStream !== stream) return;
      analyser.getByteFrequencyData(bins);
      let bassSum = 0;
      let trebleSum = 0;
      const bassCount = Math.min(8, bins.length);
      const midStart = Math.min(8, bins.length);
      const midEnd = Math.min(36, bins.length);
      for (let i = 0; i < bassCount; i += 1) bassSum += bins[i];
      for (let i = midStart; i < midEnd; i += 1) trebleSum += bins[i];
      const bass = bassCount > 0 ? Math.min(1, bassSum / (bassCount * 185)) : 0;
      const treble = midEnd > midStart ? Math.min(1, trebleSum / ((midEnd - midStart) * 165)) : 0;
      audioMetrics.bass = bass;
      audioMetrics.treble = treble;
      audioMetrics.level = Math.min(1, bass * 0.55 + treble * 0.55);
      audioMetrics.active = true;
      audioMetrics.source = "mic";
      micRafId = requestAnimationFrame(sample);
    };
    micRafId = requestAnimationFrame(sample);
  } catch {
    // Graceful fallback: orb still animates in listening state & pulses on transcripts.
  }
}

function attachOutputAudioMeter(audioEl) {
  if (typeof window === "undefined" || typeof requestAnimationFrame !== "function") return;
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx || typeof audioEl?.play !== "function") return;
  try {
    const ctx = new AudioCtx();
    if (typeof ctx.createMediaElementSource !== "function") {
      ctx.close?.();
      return;
    }
    outAudioCtx = ctx;
    if (ctx.state === "suspended" && typeof ctx.resume === "function") {
      ctx.resume().catch(() => {});
    }
    const sourceNode = ctx.createMediaElementSource(audioEl);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 128;
    analyser.smoothingTimeConstant = 0.75;
    sourceNode.connect(analyser);
    analyser.connect(ctx.destination);

    const bins = new Uint8Array(analyser.frequencyBinCount);
    const sample = () => {
      if (activeAudioEl !== audioEl || !outAudioCtx) return;
      analyser.getByteFrequencyData(bins);
      let bassSum = 0;
      let trebleSum = 0;
      for (let i = 0; i < Math.min(10, bins.length); i += 1) bassSum += bins[i];
      for (let i = 10; i < Math.min(40, bins.length); i += 1) trebleSum += bins[i];
      audioMetrics.bass = Math.min(1, bassSum / (10 * 190));
      audioMetrics.treble = Math.min(1, trebleSum / (30 * 165));
      audioMetrics.level = Math.min(1, audioMetrics.bass * 0.5 + audioMetrics.treble * 0.6);
      audioMetrics.active = true;
      audioMetrics.source = "tts_audio";
      outRafId = requestAnimationFrame(sample);
    };
    outRafId = requestAnimationFrame(sample);
  } catch {
    // Fallback gracefully without touching audio element playback.
  }
}

function startSyntheticVoiceMeter() {
  if (typeof requestAnimationFrame !== "function") {
    pulseAudioMeter(0.5, "browser_tts");
    return;
  }
  stopOutputMeters();
  const startedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
  const tick = () => {
    if (!lastSpokenRecord.isSpeaking) {
      stopOutputMeters();
      return;
    }
    const now = typeof performance !== "undefined" ? performance.now() : Date.now();
    const t = (now - startedAt) * 0.001;
    const cadence = 0.42 + 0.28 * Math.sin(t * 7.4) + 0.16 * Math.sin(t * 13.1);
    audioMetrics.bass = Math.max(0.18, Math.min(0.9, cadence * 0.92));
    audioMetrics.treble = Math.max(0.18, Math.min(0.95, 0.35 + 0.35 * Math.cos(t * 11.3)));
    audioMetrics.level = Math.max(0.22, Math.min(0.95, cadence));
    audioMetrics.active = true;
    audioMetrics.source = "browser_tts";
    synthRafId = requestAnimationFrame(tick);
  };
  synthRafId = requestAnimationFrame(tick);
}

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
    if (interim || finalText) {
      pulseAudioMeter(finalText ? 0.85 : 0.58, "mic");
    }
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
    stopMicAudioMeter();
    onEnd?.();
  };

  try {
    recognition.start();
    startMicAudioMeter();
    return recognition;
  } catch (err) {
    stopMicAudioMeter();
    onError?.(err?.message || "Could not start microphone.", "start-failed");
    return null;
  }
}

export function stopSpeechRecognition(recognition, { abort = true } = {}) {
  stopMicAudioMeter();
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
  stopOutputMeters();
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

  attachOutputAudioMeter(audio);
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
    stopOutputMeters();
    lastSpokenRecord = { text, endedAt: Date.now(), isSpeaking: false };
    onEnd?.();
  };

  lastSpokenRecord = { text, endedAt: 0, isSpeaking: true };
  utterance.onstart = () => {
    lastSpokenRecord = { text, endedAt: 0, isSpeaking: true };
    startSyntheticVoiceMeter();
    onStart?.({ mode: "browser_tts", voiceName: preferred.name });
  };
  utterance.onboundary = () => {
    pulseAudioMeter(0.85, "browser_tts");
  };
  utterance.onend = markFinished;
  utterance.onerror = (evt) => {
    onError?.(`Browser speech error (${evt?.error || "playback failed"}).`);
    markFinished();
  };

  try {
    startSyntheticVoiceMeter();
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
      startSyntheticVoiceMeter();
      onStart?.({ mode: "browser_tts", voiceName: preferred.name });
    };
    utterance.onboundary = () => {
      pulseAudioMeter(0.85, "browser_tts");
    };
    utterance.onend = () => {
      stopOutputMeters();
      markFinished();
    };
    utterance.onerror = () => {
      if (finished) return;
      finished = true;
      stopOutputMeters();
      lastSpokenRecord = { text: trimmed, endedAt: Date.now(), isSpeaking: false };
      onStatusNotice?.(`Browser speech engine could not speak ${langMeta.label}; switching check...`);
      onEnd?.();
    };

    try {
      startSyntheticVoiceMeter();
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
  stopOutputMeters();
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore
    }
  }
}

export function stopAllVoiceAudio() {
  stopMicAudioMeter();
  stopSpeaking();
}
