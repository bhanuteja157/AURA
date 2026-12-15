import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Send,
  Volume2,
  VolumeX,
  Mic,
  MicOff,
  Square,
  Plus,
  Trash2,
  MessageSquare,
  Moon,
  Coffee,
  Sparkles,
  AlertCircle,
  Globe,
  ShieldAlert,
  ClipboardList,
  MonitorCheck,
  Download,
} from "lucide-react";
import VoiceOrb from "./VoiceOrb";
import { SUPPORTED_LANGUAGES } from "../config/apiConfig";
import {
  getSpeechCapabilities,
  isLikelySelfEcho,
  speakText,
  startSpeechRecognition,
  stopSpeaking,
  stopSpeechRecognition,
} from "../services/speechService";

const SCREENING_ANSWERS = [
  { label: "Not at all (0)", value: "not at all" },
  { label: "Several days (1)", value: "several days" },
  { label: "More than half (2)", value: "more than half the days" },
  { label: "Nearly every day (3)", value: "nearly every day" },
];

const DISC_LABELS = {
  D: "Direct & Brief (D)",
  I: "Warm & Conversational (I)",
  S: "Calm & Unhurried (S)",
  C: "Clear & Structured (C)",
};

export default function SanctuaryChat({
  api,
  services,
  sessions,
  activeSession,
  onSelectSession,
  onNewSession,
  onDeleteSession,
  onAppendMessage,
  onSetLanguage,
  onUpdateAlias,
  onOpenEscalation,
  onNavigateTab,
  onPlanSelected,
}) {
  const [inputText, setInputText] = useState("");
  const [interimText, setInterimText] = useState("");
  const [orbState, setOrbState] = useState("idle");
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [micMuted, setMicMuted] = useState(false);
  const [voiceSessionActive, setVoiceSessionActive] = useState(false);
  const [speechNotice, setSpeechNotice] = useState("");
  const [nextContext, setNextContext] = useState(null);
  const [breakBanner, setBreakBanner] = useState(null);
  const [aiInsights, setAiInsights] = useState({
    discStyle: "S",
    baceBarriers: [],
    detectedIntents: [],
    emotionalConcerns: [],
    practicalStressors: [],
    personalizedActivity: null,
    clarificationNeeded: false,
    fallbackReason: null,
    latencyMs: null,
    screening: null,
    desktopTask: null,
    geminiUsed: false,
    openaiUsed: false,
    providerUsed: "local_offline",
    cloudConsentGranted: false,
    cloudConsentRequired: false,
  });

  const recognitionRef = useRef(null);
  const resumeTimerRef = useRef(null);
  const messagesEndRef = useRef(null);

  // Refs prevent stale closures across async speech synthesis and recognition events.
  const voiceSessionRef = useRef(voiceSessionActive);
  const micMutedRef = useRef(micMuted);
  const autoSpeakRef = useRef(autoSpeak);
  const orbStateRef = useRef(orbState);
  const currentLangRef = useRef(activeSession?.language || "en");

  const speechCaps = useMemo(() => getSpeechCapabilities(), []);
  const currentLang = activeSession?.language || "en";
  const langCaps = speechCaps.voicesByLang[currentLang] || {};

  useEffect(() => {
    voiceSessionRef.current = voiceSessionActive;
  }, [voiceSessionActive]);

  useEffect(() => {
    micMutedRef.current = micMuted;
  }, [micMuted]);

  useEffect(() => {
    autoSpeakRef.current = autoSpeak;
  }, [autoSpeak]);

  useEffect(() => {
    orbStateRef.current = orbState;
  }, [orbState]);

  useEffect(() => {
    currentLangRef.current = currentLang;
  }, [currentLang]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeSession?.messages?.length]);

  const clearScheduledResume = useCallback(() => {
    if (resumeTimerRef.current) {
      clearTimeout(resumeTimerRef.current);
      resumeTimerRef.current = null;
    }
  }, []);

  const stopListening = useCallback((abort = true) => {
    clearScheduledResume();
    if (recognitionRef.current) {
      stopSpeechRecognition(recognitionRef.current, { abort });
      recognitionRef.current = null;
    }
    setInterimText("");
  }, [clearScheduledResume]);

  // Cleanup microphone & TTS cleanly on unmount or session switch.
  useEffect(() => {
    return () => {
      clearScheduledResume();
      stopSpeechRecognition(recognitionRef.current, { abort: true });
      stopSpeaking();
    };
  }, [clearScheduledResume]);

  // Sync SafeBridge context, Desktop session timer, and AI session metadata.
  useEffect(() => {
    let cancelled = false;
    async function loadSessionContext() {
      if (services?.healthcare?.available && activeSession?.sessionId) {
        try {
          const nxt = await api.getNextSafeBridgeActivity({
            sessionId: activeSession.sessionId,
            isSessionResume: true,
          });
          if (!cancelled) setNextContext(nxt);
        } catch {
          if (!cancelled) setNextContext(null);
        }
      }
      if (services?.desktop?.available) {
        try {
          const sess = await api.getDesktopSessionTimer();
          if (!cancelled && (sess.break_recommended || sess.conversation_paused || sess.state === "awaiting_patient_response")) {
            setBreakBanner(sess);
          } else if (!cancelled) {
            setBreakBanner(null);
          }
        } catch {
          // optional desktop timer
        }
      }
      if (services?.ai?.available && activeSession?.sessionId) {
        try {
          const snap = await api.getAiSession(activeSession.sessionId);
          if (!cancelled && snap) {
            setAiInsights((prev) => ({
              ...prev,
              discStyle: snap.disc_style || prev.discStyle,
              baceBarriers: snap.bace_barriers || [],
              emotionalConcerns: snap.emotional_concerns || [],
              practicalStressors: snap.practical_stressors || [],
              cloudConsentGranted: Boolean(snap.cloud_ai_consent),
              screening: snap.screening || null,
            }));
          }
        } catch {
          // new session not yet created on backend
        }
      }
    }
    loadSessionContext();
    return () => {
      cancelled = true;
    };
  }, [api, services?.healthcare?.available, services?.desktop?.available, services?.ai?.available, activeSession?.sessionId]);

  const submitMessageRef = useRef(null);

  const beginListening = useCallback(() => {
    if (micMutedRef.current) {
      setSpeechNotice("Microphone is muted. Unmute to continue voice conversation.");
      return;
    }
    if (orbStateRef.current === "speaking" || orbStateRef.current === "thinking") {
      return;
    }
    stopListening(true);
    stopSpeaking();
    setSpeechNotice("");
    setInterimText("");
    setOrbState("listening");

    const rec = startSpeechRecognition({
      languageCode: currentLangRef.current,
      onTranscript: ({ finalText, interimText: interim }) => {
        if (interim) {
          if (isLikelySelfEcho(interim)) {
            setInterimText("");
          } else {
            setInterimText(interim);
          }
        }
        if (finalText) {
          if (isLikelySelfEcho(finalText)) {
            setInterimText("");
            setSpeechNotice("Filtered AURA speaker echo — waiting for your voice.");
            return;
          }
          setInterimText("");
          stopListening(true);
          submitMessageRef.current?.(finalText, { fromVoice: true });
        }
      },
      onError: (msg, code) => {
        recognitionRef.current = null;
        if (code === "not-allowed" || code === "service-not-allowed") {
          setVoiceSessionActive(false);
        }
        setSpeechNotice(msg);
        setOrbState((prev) => (prev === "listening" ? "idle" : prev));
      },
      onEnd: () => {
        recognitionRef.current = null;
        setOrbState((prev) => (prev === "listening" ? "idle" : prev));
      },
    });

    if (!rec) {
      setVoiceSessionActive(false);
      setOrbState("idle");
    } else {
      recognitionRef.current = rec;
    }
  }, [stopListening]);

  const scheduleListeningResume = useCallback(() => {
    clearScheduledResume();
    if (!voiceSessionRef.current || micMutedRef.current || orbStateRef.current === "escalation") {
      return;
    }
    resumeTimerRef.current = setTimeout(() => {
      if (voiceSessionRef.current && !micMutedRef.current && orbStateRef.current === "idle") {
        beginListening();
      }
    }, 450);
  }, [beginListening, clearScheduledResume]);

  const speakResponse = useCallback(
    (text, langOverride = null, { haltAutoResume = false } = {}) => {
      if (!autoSpeakRef.current || !text) {
        if (!haltAutoResume) {
          setOrbState("idle");
          scheduleListeningResume();
        }
        return;
      }
      // Pause microphone while AURA speaks so it never recognizes its own voice.
      stopListening(true);
      const targetLang = langOverride || currentLangRef.current;
      speakText(text, targetLang, {
        onStart: () => setOrbState("speaking"),
        onEnd: () => {
          setOrbState((prev) => (prev === "escalation" ? "escalation" : "idle"));
          if (!haltAutoResume) {
            scheduleListeningResume();
          }
        },
      });
    },
    [scheduleListeningResume, stopListening]
  );

  const applyAiResponse = useCallback(
    (aiRes) => {
      const reply = aiRes.reply_text || JSON.stringify(aiRes);
      const spokenText = aiRes.voice_text || reply;
      const respLang = aiRes.language || currentLangRef.current;
      if (respLang && respLang !== currentLangRef.current) {
        onSetLanguage(respLang);
      }

      setAiInsights({
        discStyle: aiRes.disc_style || "S",
        baceBarriers: aiRes.bace_barriers || [],
        detectedIntents: aiRes.detected_intents || [],
        emotionalConcerns: aiRes.emotional_concerns || [],
        practicalStressors: aiRes.practical_stressors || [],
        personalizedActivity: aiRes.personalized_activity || null,
        clarificationNeeded: Boolean(aiRes.clarification_needed),
        fallbackReason: aiRes.fallback_reason || null,
        latencyMs: aiRes.latency_ms ?? null,
        screening: aiRes.screening || null,
        desktopTask: aiRes.desktop_task || null,
        geminiUsed: Boolean(aiRes.gemini_used),
        openaiUsed: Boolean(aiRes.openai_used),
        providerUsed: aiRes.provider_used || (aiRes.gemini_used ? "gemini" : "local_offline"),
        cloudConsentGranted: Boolean(aiRes.cloud_consent_granted),
        cloudConsentRequired: Boolean(aiRes.cloud_consent_required),
      });

      if (aiRes.session_timer) {
        setBreakBanner(aiRes.session_timer);
      }
      if (aiRes.healthcare_data?.safebridge_plan_id) {
        onPlanSelected?.(aiRes.healthcare_data.safebridge_plan_id);
      }
      if (aiRes.healthcare_data?.next_activity) {
        setNextContext(aiRes.healthcare_data);
      }

      const downloadUrl =
        aiRes.intent === "clinical_handoff_pdf" && aiRes.healthcare_data?.download_url
          ? api.getHandoffPdfUrl(aiRes.healthcare_data.download_url)
          : null;

      onAppendMessage({
        role: "assistant",
        text: reply,
        language: respLang,
        source: "ai_engine",
        meta: {
          intent: aiRes.intent,
          detectedIntents: aiRes.detected_intents || [],
          risk_level: aiRes.risk_level,
          disc_style: aiRes.disc_style,
          clarificationNeeded: Boolean(aiRes.clarification_needed),
          personalizedActivity: aiRes.personalized_activity || null,
          providers: Array.isArray(aiRes.healthcare_data?.providers)
            ? aiRes.healthcare_data.providers.slice(0, 3)
            : null,
          downloadUrl,
          pdfFilename: aiRes.healthcare_data?.pdf_filename || null,
        },
      });

      const isCrisisOrUrgent =
        aiRes.risk_level === "crisis" ||
        aiRes.risk_level === "urgent" ||
        Boolean(aiRes.safebridge?.escalated);

      if (isCrisisOrUrgent) {
        setVoiceSessionActive(false);
        setOrbState("escalation");
        onOpenEscalation(
          [],
          "Immediate confidential human support (Tele-MANAS 14416 / Emergency 112). Nonessential desktop tasks were paused for your safety."
        );
        speakResponse(spokenText, respLang, { haltAutoResume: true });
        return;
      }

      speakResponse(spokenText, respLang);
    },
    [api, onAppendMessage, onOpenEscalation, onPlanSelected, onSetLanguage, speakResponse]
  );

  const submitMessage = useCallback(
    async (rawText, { fromVoice = false } = {}) => {
      const trimmed = String(rawText || "").trim();
      if (!trimmed) return;

      clearScheduledResume();
      stopListening(true);
      stopSpeaking();
      setInputText("");
      setInterimText("");
      setSpeechNotice("");

      onAppendMessage({
        role: "user",
        text: trimmed,
        language: currentLangRef.current,
        source: fromVoice ? "voice" : "user",
      });
      setOrbState("thinking");

      // 1. Call AI Engine when available (handles multilingual intake, PHQ-9/GAD-7, DiSC/BACE, Desktop tasks, SafeBridge & Handoff).
      if (services?.ai?.available) {
        try {
          const aiRes = await api.sendAiMessage({
            sessionId: activeSession.sessionId,
            userText: trimmed,
            language: currentLangRef.current,
            context: {
              safebridge_next: nextContext?.next_activity || null,
              input_mode: fromVoice ? "voice" : "text",
            },
          });
          applyAiResponse(aiRes);
          return;
        } catch (err) {
          onAppendMessage({
            role: "system",
            text: `AI Engine request error: ${err.message}`,
            language: currentLangRef.current,
            source: "service_error",
          });
          setOrbState("idle");
          return;
        }
      }

      // 2. Fallback: SafeBridge direct check if AI Engine (8002/8000) is offline.
      let triage = null;
      if (services?.healthcare?.available) {
        try {
          triage = await api.assessSafeBridge({
            sessionId: activeSession.sessionId,
            text: trimmed,
            riskScore: 0.0,
            language: currentLangRef.current,
          });
          if (triage.escalate) {
            setVoiceSessionActive(false);
            setOrbState("escalation");
            onAppendMessage({
              role: "assistant",
              text: triage.guidance,
              language: currentLangRef.current,
              source: "safebridge_triage",
              escalation: triage,
            });
            onOpenEscalation(triage.helpline_resources, triage.guidance);
            speakResponse(triage.guidance, currentLangRef.current, { haltAutoResume: true });
            return;
          }
        } catch {
          // handled below
        }
      }

      // Report honestly when AI Engine is offline without fabricating AI responses.
      const offlineNotice = triage
        ? `SafeBridge check recorded (severity: ${triage.severity}). ${triage.guidance} Note: AI Engine (port 8002) is currently offline, so live AI conversational generation is unavailable.`
        : "AI Engine (port 8002) is currently offline. Live SafeBridge triage, care discovery, check-ins, and handoff tools remain available in the tabs above.";
      onAppendMessage({
        role: "system",
        text: offlineNotice,
        language: currentLangRef.current,
        source: "offline_notice",
      });
      setOrbState("idle");
    },
    [
      activeSession?.sessionId,
      api,
      applyAiResponse,
      clearScheduledResume,
      nextContext?.next_activity,
      onAppendMessage,
      onOpenEscalation,
      services?.ai?.available,
      services?.healthcare?.available,
      speakResponse,
      stopListening,
    ]
  );

  useEffect(() => {
    submitMessageRef.current = submitMessage;
  }, [submitMessage]);

  const handleToggleListen = () => {
    if (orbState === "speaking") {
      // Barge-in / interrupt speech and immediately listen for patient!
      stopSpeaking();
      setOrbState("idle");
      if (!micMuted && speechCaps.recognitionSupported) {
        setVoiceSessionActive(true);
        beginListening();
      }
      return;
    }

    if (orbState === "listening") {
      setVoiceSessionActive(false);
      stopListening(true);
      setOrbState("idle");
      return;
    }

    if (micMuted) {
      setMicMuted(false);
      micMutedRef.current = false;
    }
    setVoiceSessionActive(true);
    voiceSessionRef.current = true;
    beginListening();
  };

  const handleToggleMute = () => {
    const nextMuted = !micMuted;
    setMicMuted(nextMuted);
    micMutedRef.current = nextMuted;
    if (nextMuted) {
      stopListening(true);
      setSpeechNotice("Microphone muted. Voice output continues unless muted separately.");
      if (orbState === "listening") setOrbState("idle");
    } else {
      setSpeechNotice("");
      if (voiceSessionRef.current && orbState !== "speaking" && orbState !== "thinking") {
        beginListening();
      }
    }
  };

  const handleCancelOrInterrupt = () => {
    setVoiceSessionActive(false);
    voiceSessionRef.current = false;
    clearScheduledResume();
    stopListening(true);
    stopSpeaking();
    setOrbState("idle");
    setSpeechNotice("Voice session paused cleanly.");
  };

  const handleStartScreening = async (instrument) => {
    if (!services?.ai?.available) return;
    setOrbState("thinking");
    try {
      const res = await api.startScreening({
        sessionId: activeSession.sessionId,
        instrument,
        language: currentLang,
      });
      applyAiResponse(res);
    } catch (err) {
      setSpeechNotice(err.message);
      setOrbState("idle");
    }
  };

  const handleAnswerScreening = async (answerPhrase) => {
    if (!services?.ai?.available) return;
    onAppendMessage({ role: "user", text: answerPhrase, language: currentLang, source: "screening_reply" });
    setOrbState("thinking");
    try {
      const res = await api.answerScreening({
        sessionId: activeSession.sessionId,
        answer: answerPhrase,
        language: currentLang,
      });
      applyAiResponse(res);
    } catch (err) {
      setSpeechNotice(err.message);
      setOrbState("idle");
    }
  };

  const handleCloudConsent = async (allowCloud) => {
    if (!services?.ai?.available) return;
    try {
      const res = await api.setCloudConsent({
        sessionId: activeSession.sessionId,
        cloudAiConsent: allowCloud,
      });
      setAiInsights((prev) => ({
        ...prev,
        cloudConsentGranted: Boolean(res.cloud_ai_consent),
        cloudConsentRequired: false,
      }));
      onAppendMessage({
        role: "system",
        text: res.message,
        language: currentLang,
        source: "privacy_consent",
      });
    } catch (err) {
      setSpeechNotice(err.message);
    }
  };

  const handleSend = (e) => {
    e?.preventDefault();
    submitMessage(inputText, { fromVoice: false });
  };

  return (
    <div className="grid gap-5 lg:grid-cols-12">
      {/* Left Sidebar: Anonymous Sessions, Language & Adaptive Personalization */}
      <aside className="space-y-4 lg:col-span-4">
        <div className="rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-4 backdrop-blur">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-teal-100">Anonymous Sessions</h2>
            <button
              type="button"
              onClick={() => onNewSession()}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-500/20 px-2.5 py-1 text-xs font-medium text-teal-200 hover:bg-teal-500/30"
            >
              <Plus className="h-3.5 w-3.5" /> New
            </button>
          </div>
          <p className="mt-1 text-[11px] text-slate-400">
            No registration required. Stored locally only.
          </p>

          <div className="mt-3">
            <label className="block text-[11px] text-slate-400">Optional Local Alias</label>
            <input
              type="text"
              value={activeSession?.patientAlias || ""}
              onChange={(e) => onUpdateAlias(e.target.value)}
              placeholder="e.g., Meera (Local Session)"
              className="mt-1 w-full rounded-lg border border-slate-700/80 bg-slate-900/70 px-2.5 py-1.5 text-xs text-slate-100 focus:border-teal-400 focus:outline-none"
            />
          </div>

          <div className="mt-3 max-h-40 space-y-1.5 overflow-y-auto pr-1">
            {sessions.map((s) => {
              const active = s.sessionId === activeSession?.sessionId;
              return (
                <div
                  key={s.sessionId}
                  className={`flex items-center justify-between rounded-xl border px-3 py-2 text-xs transition ${
                    active
                      ? "border-teal-400/50 bg-teal-500/15 text-teal-100"
                      : "border-slate-800 bg-slate-900/40 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectSession(s.sessionId)}
                    className="flex flex-1 items-center gap-2 text-left"
                  >
                    <MessageSquare className="h-3.5 w-3.5 shrink-0 text-teal-300" />
                    <div className="min-w-0">
                      <div className="truncate font-medium">{s.label}</div>
                      <div className="truncate font-mono text-[10px] text-slate-400">
                        {s.sessionId}
                      </div>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteSession(s.sessionId)}
                    aria-label={`Delete ${s.label}`}
                    className="ml-2 rounded p-1 text-slate-400 hover:bg-rose-500/20 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              );
            })}
          </div>
        </div>

        {/* Language Selection (5 regional languages) */}
        <div className="rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-teal-100">
            <Globe className="h-4 w-4 text-teal-300" />
            Voice &amp; Text Language
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2">
            {SUPPORTED_LANGUAGES.map((lang) => {
              const selected = currentLang === lang.code;
              return (
                <button
                  key={lang.code}
                  type="button"
                  onClick={() => onSetLanguage(lang.code)}
                  className={`rounded-xl border px-3 py-2 text-left text-xs transition ${
                    selected
                      ? "border-teal-400 bg-teal-500/20 text-teal-100"
                      : "border-slate-800 bg-slate-900/50 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <div className="font-semibold">{lang.nativeLabel}</div>
                  <div className="text-[10px] text-slate-400">{lang.label}</div>
                </button>
              );
            })}
          </div>
          <p className="mt-2.5 text-[11px] text-slate-400">
            Browser voice:{" "}
            {speechCaps.recognitionSupported ? "Speech input ready" : "Text fallback ready"} •{" "}
            {speechCaps.synthesisSupported
              ? langCaps.ttsVoiceAvailable
                ? `TTS voice (${langCaps.voiceName})`
                : "TTS fallback voice (browser-dependent)"
              : "TTS unsupported"}
          </p>
        </div>

        {/* Adaptive Understanding (DiSC tone & BACE barriers) + Optional Self-Check */}
        <div className="rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-4 text-xs">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 font-semibold text-teal-100">
              <ClipboardList className="h-4 w-4 text-teal-300" />
              Adaptive Check-In &amp; Style
            </span>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                services?.ai?.geminiConfigured || aiInsights.openaiUsed
                  ? "bg-emerald-500/20 text-emerald-200"
                  : "bg-slate-800 text-slate-300"
              }`}
            >
              {services?.ai?.available
                ? aiInsights.openaiUsed
                  ? "OpenAI Fallback"
                  : services.ai.geminiConfigured
                    ? "Gemini Live"
                    : "Offline Fallback Mode"
                : "AI Offline"}
            </span>
          </div>
          <p className="mt-1.5 text-[11px] text-slate-300">
            Pace: <strong className="text-teal-200">{DISC_LABELS[aiInsights.discStyle] || aiInsights.discStyle}</strong>
          </p>
          {aiInsights.emotionalConcerns?.length > 0 || aiInsights.practicalStressors?.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-1">
              {aiInsights.emotionalConcerns.map((c) => (
                <span
                  key={`em_${c}`}
                  className="rounded-full border border-teal-500/30 bg-teal-500/10 px-2 py-0.5 text-[10px] text-teal-200"
                >
                  {c.replace(/_/g, " ")}
                </span>
              ))}
              {aiInsights.practicalStressors.map((s) => (
                <span
                  key={`st_${s}`}
                  className="rounded-full border border-indigo-400/30 bg-indigo-500/10 px-2 py-0.5 text-[10px] text-indigo-200"
                >
                  {s.replace(/_/g, " ")}
                </span>
              ))}
            </div>
          ) : null}
          {aiInsights.baceBarriers?.length > 0 ? (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {aiInsights.baceBarriers.map((b) => (
                <span
                  key={b}
                  className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[10px] text-cyan-200"
                >
                  {b.replace(/_/g, " ")}
                </span>
              ))}
            </div>
          ) : (
            <p className="mt-1 text-[11px] text-slate-400">
              No diagnostic labels — AURA gently removes cost, stigma, or time barriers.
            </p>
          )}
          {aiInsights.personalizedActivity ? (
            <div className="mt-2.5 rounded-lg border border-emerald-500/25 bg-emerald-950/25 p-2 text-[11px] text-emerald-100">
              <strong className="text-emerald-200">Personalized Step:</strong> {aiInsights.personalizedActivity}
            </div>
          ) : null}
          {services?.ai?.available ? (
            <div className="mt-3 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => handleStartScreening("phq9")}
                className="rounded-lg border border-teal-500/35 bg-teal-500/15 px-2.5 py-1 text-[11px] font-medium text-teal-100 hover:bg-teal-500/25"
              >
                PHQ-9 Check-In
              </button>
              <button
                type="button"
                onClick={() => handleStartScreening("gad7")}
                className="rounded-lg border border-cyan-500/35 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-medium text-cyan-100 hover:bg-cyan-500/25"
              >
                GAD-7 Check-In
              </button>
            </div>
          ) : null}
        </div>

        {/* SafeBridge Next Cue */}
        {nextContext?.next_activity ? (
          <div className="rounded-2xl border border-cyan-500/25 bg-cyan-950/25 p-4">
            <div className="flex items-center gap-2 text-xs font-semibold text-cyan-200">
              <Sparkles className="h-4 w-4" />
              SafeBridge Next Conversation Cue
            </div>
            <p className="mt-1.5 text-xs text-slate-200">{nextContext.conversation_prompt}</p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-cyan-200/80">
              {nextContext.reminder_time ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-cyan-500/15 px-2 py-0.5">
                  <Moon className="h-3 w-3" /> Reminder {nextContext.reminder_time}
                </span>
              ) : null}
              <button
                type="button"
                onClick={() => onNavigateTab("safebridge")}
                className="text-teal-300 underline hover:text-teal-200"
              >
                Open SafeBridge Plan
              </button>
            </div>
          </div>
        ) : null}
      </aside>

      {/* Main Voice-First Sanctuary Canvas */}
      <section className="flex flex-col rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-4 sm:p-6 lg:col-span-8">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-3">
          <div>
            <h2 className="text-base font-semibold text-white">AURA Sanctuary</h2>
            <p className="text-xs text-slate-400">
              Voice-First Session • ID: <span className="font-mono text-teal-300">{activeSession?.sessionId}</span>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleToggleMute}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                micMuted
                  ? "border-amber-400/50 bg-amber-500/15 text-amber-100"
                  : "border-slate-700 bg-slate-900/70 text-slate-200 hover:border-teal-400/50"
              }`}
            >
              {micMuted ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5 text-teal-300" />}
              {micMuted ? "Mic Muted" : "Mute Mic"}
            </button>

            <button
              type="button"
              onClick={handleCancelOrInterrupt}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/70 px-2.5 py-1.5 text-xs text-slate-200 hover:border-rose-400/50"
            >
              <Square className="h-3 w-3 text-rose-300" />
              {orbState === "speaking" ? "Interrupt" : "Stop Voice"}
            </button>

            <button
              type="button"
              onClick={() => {
                if (autoSpeak) stopSpeaking();
                setAutoSpeak((v) => !v);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/70 px-2.5 py-1.5 text-xs text-slate-200 hover:border-teal-400/50"
            >
              {autoSpeak ? <Volume2 className="h-3.5 w-3.5 text-teal-300" /> : <VolumeX className="h-3.5 w-3.5 text-slate-400" />}
              {autoSpeak ? "Voice Reply On" : "Voice Reply Muted"}
            </button>

            <button
              type="button"
              onClick={() => onOpenEscalation([], "Immediate support requested from Sanctuary.")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/25"
            >
              <ShieldAlert className="h-3.5 w-3.5" /> Support 14416
            </button>
          </div>
        </div>

        {breakBanner && (breakBanner.break_recommended || breakBanner.conversation_paused || breakBanner.state === "on_break" || breakBanner.state === "awaiting_patient_response") ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-100">
            <span className="inline-flex items-center gap-2">
              <Coffee className="h-4 w-4 text-amber-300" />
              {breakBanner.voice_prompt || "You have been focusing steadily — consider a calm 5-minute break."}
            </span>
            <div className="flex items-center gap-2">
              {breakBanner.awaiting_patient_response ? (
                <button
                  type="button"
                  onClick={() => submitMessage("I'm back and ready to continue calmly")}
                  className="rounded-lg bg-emerald-400/25 px-2.5 py-1 font-medium text-emerald-100 hover:bg-emerald-400/35"
                >
                  Resume Session
                </button>
              ) : breakBanner.break_recommended ? (
                <button
                  type="button"
                  onClick={() => submitMessage("Start a 5 minute break")}
                  className="rounded-lg bg-amber-400/25 px-2.5 py-1 font-medium text-amber-100 hover:bg-amber-400/35"
                >
                  Start 5m Break
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => onNavigateTab("desktop")}
                className="rounded-lg bg-slate-900/60 px-2.5 py-1 font-medium text-amber-100 hover:bg-slate-800"
              >
                Manage Break
              </button>
            </div>
          </div>
        ) : null}

        {/* Active One-Question-at-a-Time PHQ-9 / GAD-7 Reflection */}
        {aiInsights.screening?.active ? (
          <div className="mt-3 rounded-xl border border-teal-400/35 bg-teal-950/35 p-3.5 text-xs">
            <div className="flex items-center justify-between text-teal-200">
              <span className="font-semibold uppercase">
                {aiInsights.screening.instrument} Optional Self-Reflection ({aiInsights.screening.current_index + 1}/{aiInsights.screening.total_questions})
              </span>
              <span>Non-diagnostic • Speak or tap response</span>
            </div>
            <p className="mt-1.5 text-sm text-white">{aiInsights.screening.current_question}</p>
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {SCREENING_ANSWERS.map((ans) => (
                <button
                  key={ans.value}
                  type="button"
                  onClick={() => handleAnswerScreening(ans.value)}
                  className="rounded-lg border border-teal-400/40 bg-teal-500/15 px-2.5 py-1 text-[11px] font-medium text-teal-100 hover:bg-teal-500/30"
                >
                  {ans.label}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        {/* Informed Cloud AI Consent Gate (Zero Checkboxes) */}
        {aiInsights.cloudConsentRequired && !aiInsights.cloudConsentGranted ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/35 bg-amber-950/25 px-3.5 py-2.5 text-xs text-amber-100">
            <div>
              <div className="font-semibold text-amber-200">
                Informed Cloud AI Consent (Privacy Protected)
              </div>
              <p className="mt-0.5 text-slate-200">
                Sensitive patient health details stay strictly on this device unless you consent to Gemini / OpenAI assistance.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => handleCloudConsent(true)}
                className="rounded-lg bg-teal-500 px-3 py-1 font-semibold text-slate-950 hover:bg-teal-400"
              >
                Allow Consented Cloud AI
              </button>
              <button
                type="button"
                onClick={() => handleCloudConsent(false)}
                className="rounded-lg border border-slate-600 bg-slate-900 px-3 py-1 text-slate-200 hover:bg-slate-800"
              >
                Keep Strictly Local
              </button>
            </div>
          </div>
        ) : null}

        {/* Conversational Desktop Action Proposal Banner (No checkboxes) */}
        {aiInsights.desktopTask && ["proposed", "paused", "running"].includes(aiInsights.desktopTask.state) ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-400/35 bg-sky-950/30 px-3.5 py-2.5 text-xs text-sky-100">
            <div>
              <div className="flex items-center gap-1.5 font-semibold text-sky-200">
                <MonitorCheck className="h-4 w-4" />
                Desktop Consent Request ({aiInsights.desktopTask.state})
              </div>
              <p className="mt-0.5 text-slate-200">{aiInsights.desktopTask.human_summary}</p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => submitMessage("Yes, go ahead")}
                className="rounded-lg bg-teal-500 px-3 py-1 font-semibold text-slate-950 hover:bg-teal-400"
              >
                Yes, Go Ahead
              </button>
              <button
                type="button"
                onClick={() => submitMessage("No, cancel that")}
                className="rounded-lg border border-slate-600 bg-slate-900 px-3 py-1 text-slate-200 hover:bg-slate-800"
              >
                No / Cancel
              </button>
            </div>
          </div>
        ) : null}

        {/* Primary Voice Interface */}
        <VoiceOrb
          state={orbState}
          recognitionSupported={speechCaps.recognitionSupported}
          micMuted={micMuted}
          voiceSessionActive={voiceSessionActive}
          onToggleListen={handleToggleListen}
          interimTranscript={interimText}
        />

        {speechNotice ? (
          <div className="mb-3 flex items-center gap-2 rounded-xl border border-sky-400/30 bg-sky-500/10 px-3 py-2 text-xs text-sky-200">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{speechNotice}</span>
          </div>
        ) : null}

        {/* Conversation History */}
        <div className="flex-1 space-y-3 overflow-y-auto rounded-xl border border-slate-800/80 bg-[#060d18]/70 p-4 min-h-[220px] max-h-[340px]">
          {(activeSession?.messages || []).map((msg) => {
            const isUser = msg.role === "user";
            const isSystem = msg.role === "system";
            return (
              <div
                key={msg.id}
                className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                    isUser
                      ? "bg-teal-500/20 text-teal-50 border border-teal-400/30"
                      : isSystem
                        ? "bg-amber-500/10 text-amber-100 border border-amber-400/25 text-xs"
                        : "bg-slate-800/80 text-slate-100 border border-slate-700/70"
                  }`}
                >
                  <p className="whitespace-pre-wrap">{msg.text}</p>
                  {msg.meta?.clarificationNeeded ? (
                    <div className="mt-1.5 inline-block rounded-md border border-amber-400/35 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-200">
                      Clarification Needed Before Action
                    </div>
                  ) : null}
                  {msg.meta?.providers?.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {msg.meta.providers.map((prov) => (
                        <button
                          key={prov.provider_id}
                          type="button"
                          onClick={() => onNavigateTab("care")}
                          className="rounded-lg border border-teal-400/35 bg-teal-500/10 px-2.5 py-1 text-left text-[11px] text-teal-100 hover:bg-teal-500/20"
                        >
                          {prov.name} • ₹{prov.fee_inr} ({prov.next_available_days}d wait)
                        </button>
                      ))}
                    </div>
                  ) : null}
                  {msg.meta?.downloadUrl ? (
                    <a
                      href={msg.meta.downloadUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download Clinical Handoff PDF ({msg.meta.pdfFilename || "1 page"})
                    </a>
                  ) : null}
                  {!isUser && !isSystem ? (
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
                      <button
                        type="button"
                        onClick={() => speakResponse(msg.text, msg.language || currentLang, { haltAutoResume: true })}
                        className="inline-flex items-center gap-1 text-teal-300 hover:underline"
                      >
                        <Volume2 className="h-3 w-3" /> Replay
                      </button>
                      <span>• {msg.source || "aura"}</span>
                      {msg.meta?.intent ? <span>• {msg.meta.intent}</span> : null}
                      {msg.meta?.detectedIntents?.length > 1 ? (
                        <span>• [{msg.meta.detectedIntents.join(", ")}]</span>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
            );
          })}
          <div ref={messagesEndRef} />
        </div>

        {/* Optional Text Fallback Input */}
        <form onSubmit={handleSend} className="mt-3">
          <div className="mb-1 text-[10px] text-slate-400 uppercase tracking-wide">
            Optional Text Fallback (Voice above is primary)
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="Share what feels heavy, or tap the orb above to speak..."
              className="flex-1 rounded-xl border border-slate-700 bg-slate-900/90 px-4 py-2.5 text-sm text-white placeholder-slate-400 focus:border-teal-400 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!inputText.trim() || orbState === "thinking"}
              className="inline-flex items-center gap-1.5 rounded-xl bg-teal-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-teal-400 disabled:opacity-45"
            >
              <Send className="h-4 w-4" />
              Send
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
