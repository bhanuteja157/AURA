import React, { useCallback, useEffect, useRef, useState } from "react";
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
  ShieldAlert,
  ClipboardList,
  MonitorCheck,
  Download,
  SlidersHorizontal,
  X,
} from "lucide-react";
import VoiceOrb from "./VoiceOrb";
import { SUPPORTED_LANGUAGES } from "../config/apiConfig";
import {
  getSpeechCapabilities,
  isLikelySelfEcho,
  speakWithFallback,
  startSpeechRecognition,
  stopSpeaking,
  stopSpeechRecognition,
  subscribeVoicesChanged,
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
  const [speechSourceLabel, setSpeechSourceLabel] = useState("");
  const [pendingCloudVoiceReply, setPendingCloudVoiceReply] = useState(null);
  const [toolsDrawerOpen, setToolsDrawerOpen] = useState(false);
  const [nextContext, setNextContext] = useState(null);
  const [breakBanner, setBreakBanner] = useState(null);
  const [speechCaps, setSpeechCaps] = useState(() => getSpeechCapabilities());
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

  // Refs avoid stale closures inside asynchronous SpeechRecognition / SpeechSynthesis / Audio callbacks.
  const voiceSessionRef = useRef(voiceSessionActive);
  const micMutedRef = useRef(micMuted);
  const autoSpeakRef = useRef(autoSpeak);
  const orbStateRef = useRef(orbState);
  const currentLangRef = useRef(activeSession?.language || "en");
  const cloudConsentRef = useRef(aiInsights.cloudConsentGranted);

  const currentLang = activeSession?.language || "en";
  const currentLangMeta = SUPPORTED_LANGUAGES.find((l) => l.code === currentLang) || SUPPORTED_LANGUAGES[0];
  const langCaps = speechCaps.voicesByLang?.[currentLang] || {};

  // Subscribe cleanly to browser `voiceschanged` so regional voices update as soon as loaded.
  useEffect(() => {
    setSpeechCaps(getSpeechCapabilities());
    const unsubscribe = subscribeVoicesChanged((nextCaps) => {
      setSpeechCaps(nextCaps);
    });
    return unsubscribe;
  }, []);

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
    cloudConsentRef.current = aiInsights.cloudConsentGranted;
  }, [aiInsights.cloudConsentGranted]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeSession?.messages?.length]);

  const clearScheduledResume = useCallback(() => {
    if (resumeTimerRef.current) {
      clearTimeout(resumeTimerRef.current);
      resumeTimerRef.current = null;
    }
  }, []);

  const stopListening = useCallback(
    (abort = true) => {
      clearScheduledResume();
      if (recognitionRef.current) {
        stopSpeechRecognition(recognitionRef.current, { abort });
        recognitionRef.current = null;
      }
      setInterimText("");
    },
    [clearScheduledResume]
  );

  // Cleanup microphone & audio playback cleanly on unmount.
  useEffect(() => {
    return () => {
      clearScheduledResume();
      stopSpeechRecognition(recognitionRef.current, { abort: true });
      stopSpeaking();
    };
  }, [clearScheduledResume]);

  // Sync optional background context (SafeBridge next cue, Desktop break timer, anonymous AI session state).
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
            const consentFlag = Boolean(snap.cloud_ai_consent);
            cloudConsentRef.current = consentFlag;
            setAiInsights((prev) => ({
              ...prev,
              discStyle: snap.disc_style || prev.discStyle,
              baceBarriers: snap.bace_barriers || [],
              emotionalConcerns: snap.emotional_concerns || [],
              practicalStressors: snap.practical_stressors || [],
              cloudConsentGranted: consentFlag,
              screening: snap.screening || null,
            }));
          }
        } catch {
          // new anonymous session not yet persisted on backend
        }
      }
    }
    loadSessionContext();
    return () => {
      cancelled = true;
    };
  }, [api, services?.healthcare?.available, services?.desktop?.available, services?.ai?.available, activeSession?.sessionId]);

  const submitMessageRef = useRef(null);

  const beginListening = useCallback(
    (langOverride = null) => {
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
        languageCode: langOverride || currentLangRef.current,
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
            voiceSessionRef.current = false;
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
        voiceSessionRef.current = false;
        setOrbState("idle");
      } else {
        recognitionRef.current = rec;
      }
    },
    [stopListening]
  );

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
    async (text, langOverride = null, { haltAutoResume = false, consentOverride = null } = {}) => {
      if (!autoSpeakRef.current || !text) {
        if (!haltAutoResume) {
          setOrbState("idle");
          scheduleListeningResume();
        }
        return;
      }

      // Pause recognition so AURA never transcribes its own speaker output.
      stopListening(true);
      const targetLang = langOverride || currentLangRef.current;
      const targetMeta = SUPPORTED_LANGUAGES.find((l) => l.code === targetLang) || SUPPORTED_LANGUAGES[0];
      const hasConsent = consentOverride !== null ? Boolean(consentOverride) : cloudConsentRef.current;

      await speakWithFallback({
        text,
        languageCode: targetLang,
        sessionId: activeSession?.sessionId,
        cloudConsentGranted: hasConsent,
        synthesizeCloudTts: services?.ai?.available ? (payload) => api.synthesizeSpeech(payload) : null,
        onStart: ({ mode, voiceName } = {}) => {
          setPendingCloudVoiceReply(null);
          setSpeechSourceLabel(
            mode === "gemini_tts"
              ? `Gemini Cloud Voice (${targetMeta.speechLocale})`
              : voiceName
                ? `${voiceName} (${targetMeta.speechLocale})`
                : targetMeta.speechLocale
          );
          setOrbState("speaking");
        },
        onEnd: () => {
          setSpeechSourceLabel("");
          setOrbState((prev) => (prev === "escalation" ? "escalation" : "idle"));
          if (!haltAutoResume) {
            scheduleListeningResume();
          }
        },
        onNeedsCloudVoiceConsent: (pendingInfo) => {
          setPendingCloudVoiceReply(pendingInfo);
        },
        onStatusNotice: (notice) => {
          if (notice) setSpeechNotice(notice);
        },
      });
    },
    [activeSession?.sessionId, api, scheduleListeningResume, services?.ai?.available, stopListening]
  );

  const handleLanguageChange = (nextLang) => {
    if (nextLang === currentLang) return;
    currentLangRef.current = nextLang;
    onSetLanguage(nextLang);
    stopSpeaking();
    setPendingCloudVoiceReply(null);
    setSpeechCaps(getSpeechCapabilities());

    const meta = SUPPORTED_LANGUAGES.find((l) => l.code === nextLang) || SUPPORTED_LANGUAGES[0];
    const caps = getSpeechCapabilities();
    const voiceInfo = caps.voicesByLang?.[nextLang];
    if (!voiceInfo?.ttsVoiceAvailable && !cloudConsentRef.current) {
      setSpeechNotice(
        `Switched to ${meta.label} (${meta.speechLocale}). No native browser voice detected; allow Gemini Cloud Voice for spoken replies.`
      );
    } else {
      setSpeechNotice("");
    }

    // Re-bind live SpeechRecognition locale immediately when switching mid-conversation.
    if (voiceSessionRef.current && !micMutedRef.current && orbStateRef.current === "listening") {
      beginListening(nextLang);
    }
  };

  const applyAiResponse = useCallback(
    (aiRes) => {
      const reply = aiRes.reply_text || JSON.stringify(aiRes);
      const spokenText = aiRes.voice_text || reply;
      const respLang = aiRes.language || currentLangRef.current;
      if (respLang && respLang !== currentLangRef.current) {
        currentLangRef.current = respLang;
        onSetLanguage(respLang);
      }

      const granted = Boolean(aiRes.cloud_consent_granted);
      cloudConsentRef.current = granted;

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
        cloudConsentGranted: granted,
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
        spokenText,
        language: respLang,
        source: "ai_engine",
        meta: {
          intent: aiRes.intent,
          detectedIntents: aiRes.detected_intents || [],
          risk_level: aiRes.risk_level,
          disc_style: aiRes.disc_style,
          emotionalConcerns: aiRes.emotional_concerns || [],
          practicalStressors: aiRes.practical_stressors || [],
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
        voiceSessionRef.current = false;
        setOrbState("escalation");
        onOpenEscalation(
          [],
          "Immediate confidential human support (Tele-MANAS 14416 / Emergency 112). Nonessential desktop tasks were paused for your safety."
        );
        speakResponse(spokenText, respLang, { haltAutoResume: true, consentOverride: granted });
        return;
      }

      speakResponse(spokenText, respLang, { consentOverride: granted });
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
      setPendingCloudVoiceReply(null);

      onAppendMessage({
        role: "user",
        text: trimmed,
        language: currentLangRef.current,
        source: fromVoice ? "voice" : "user",
      });
      setOrbState("thinking");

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
            voiceSessionRef.current = false;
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
          // handled honestly below
        }
      }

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
      stopSpeaking();
      setSpeechSourceLabel("");
      setOrbState("idle");
      if (!micMuted && speechCaps.recognitionSupported) {
        setVoiceSessionActive(true);
        voiceSessionRef.current = true;
        beginListening();
      }
      return;
    }

    if (orbState === "listening") {
      setVoiceSessionActive(false);
      voiceSessionRef.current = false;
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
    setSpeechSourceLabel("");
    setOrbState("idle");
    setSpeechNotice("Voice session paused cleanly.");
  };

  const handleStartScreening = async (instrument) => {
    if (!services?.ai?.available) return;
    setToolsDrawerOpen(false);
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
    if (!services?.ai?.available) {
      setPendingCloudVoiceReply(null);
      return;
    }
    const pendingToReplay = allowCloud ? pendingCloudVoiceReply : null;
    try {
      const res = await api.setCloudConsent({
        sessionId: activeSession.sessionId,
        cloudAiConsent: allowCloud,
      });
      const granted = Boolean(res.cloud_ai_consent);
      cloudConsentRef.current = granted;
      setAiInsights((prev) => ({
        ...prev,
        cloudConsentGranted: granted,
        cloudConsentRequired: false,
      }));
      setPendingCloudVoiceReply(null);
      if (res.message) {
        onAppendMessage({
          role: "system",
          text: res.message,
          language: currentLang,
          source: "privacy_consent",
        });
      }
      if (granted && pendingToReplay?.text) {
        setSpeechNotice("");
        speakResponse(pendingToReplay.text, pendingToReplay.languageCode || currentLang, {
          consentOverride: true,
        });
      }
    } catch (err) {
      setSpeechNotice(err.message);
    }
  };

  const handleSend = (e) => {
    e?.preventDefault();
    submitMessage(inputText, { fromVoice: false });
  };

  const aiModeBadge = services?.ai?.available
    ? aiInsights.openaiUsed
      ? "OpenAI Fallback"
      : services.ai.geminiConfigured
        ? "Gemini Live"
        : "Offline Fallback Mode"
    : "AI Offline";

  const showConsentPrompt =
    (aiInsights.cloudConsentRequired && !aiInsights.cloudConsentGranted) || Boolean(pendingCloudVoiceReply);

  return (
    <div className="relative mx-auto flex max-w-3xl flex-col">
      {/* Compact Top Voice Strip (Drawer Trigger + 5 Language Pills + Subtle AI Mode Pill) */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
        <button
          type="button"
          onClick={() => setToolsDrawerOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-slate-300 transition hover:border-teal-400/40 hover:text-white"
        >
          <SlidersHorizontal className="h-3.5 w-3.5 text-teal-300" />
          <span>Sessions &amp; Tools</span>
        </button>

        <div
          className="flex flex-wrap items-center justify-center gap-1 rounded-full border border-white/10 bg-white/[0.03] p-1"
          role="group"
          aria-label="Language selector"
        >
          {SUPPORTED_LANGUAGES.map((lang) => {
            const selected = currentLang === lang.code;
            return (
              <button
                key={lang.code}
                type="button"
                onClick={() => handleLanguageChange(lang.code)}
                className={`rounded-full px-2.5 py-1 text-xs font-medium transition ${
                  selected
                    ? "bg-teal-400/20 text-teal-100"
                    : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                }`}
              >
                {lang.nativeLabel}
              </button>
            );
          })}
        </div>

        <span
          className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${
            services?.ai?.geminiConfigured || aiInsights.openaiUsed
              ? "border-emerald-400/25 bg-emerald-500/10 text-emerald-200"
              : "border-white/10 bg-white/[0.03] text-slate-400"
          }`}
        >
          {aiModeBadge}
        </span>
      </div>

      {/* Contextual Alerts (Hidden unless active) */}
      {breakBanner &&
      (breakBanner.break_recommended ||
        breakBanner.conversation_paused ||
        breakBanner.state === "on_break" ||
        breakBanner.state === "awaiting_patient_response") ? (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-amber-400/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-100 backdrop-blur">
          <span className="inline-flex items-center gap-2">
            <Coffee className="h-4 w-4 text-amber-300" />
            {breakBanner.voice_prompt || "You have been focusing steadily — consider a calm 5-minute break."}
          </span>
          <div className="flex items-center gap-2">
            {breakBanner.awaiting_patient_response ? (
              <button
                type="button"
                onClick={() => submitMessage("I'm back and ready to continue calmly")}
                className="rounded-full bg-emerald-400/25 px-3 py-1 font-medium text-emerald-100 hover:bg-emerald-400/35"
              >
                Resume Session
              </button>
            ) : breakBanner.break_recommended ? (
              <button
                type="button"
                onClick={() => submitMessage("Start a 5 minute break")}
                className="rounded-full bg-amber-400/25 px-3 py-1 font-medium text-amber-100 hover:bg-amber-400/35"
              >
                Start 5m Break
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => onNavigateTab("desktop")}
              className="rounded-full bg-white/10 px-3 py-1 font-medium text-amber-100 hover:bg-white/15"
            >
              Manage Break
            </button>
          </div>
        </div>
      ) : null}

      {/* Central Voice Sanctuary Hero */}
      <section className="flex flex-col items-center">
        <VoiceOrb
          state={orbState}
          recognitionSupported={speechCaps.recognitionSupported}
          micMuted={micMuted}
          voiceSessionActive={voiceSessionActive}
          speechSourceLabel={speechSourceLabel}
          onToggleListen={handleToggleListen}
          interimTranscript={interimText}
        />

        {/* Minimal Frosted Voice Action Pill Bar */}
        <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={handleToggleMute}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
              micMuted
                ? "border-amber-400/50 bg-amber-500/15 text-amber-100"
                : "border-white/10 bg-white/[0.04] text-slate-300 hover:border-teal-400/40"
            }`}
          >
            {micMuted ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5 text-teal-300" />}
            {micMuted ? "Mic Muted" : "Mute Mic"}
          </button>

          <button
            type="button"
            onClick={handleCancelOrInterrupt}
            className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-slate-300 transition hover:border-rose-400/45 hover:text-rose-100"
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
            className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-slate-300 transition hover:border-teal-400/40"
          >
            {autoSpeak ? <Volume2 className="h-3.5 w-3.5 text-teal-300" /> : <VolumeX className="h-3.5 w-3.5 text-slate-400" />}
            {autoSpeak ? "Voice Reply On" : "Voice Reply Muted"}
          </button>
        </div>

        <p className="mt-2 text-[11px] text-slate-500">
          {currentLangMeta.speechLocale} •{" "}
          {langCaps.ttsVoiceAvailable
            ? `Browser voice ready (${langCaps.voiceName})`
            : aiInsights.cloudConsentGranted
              ? "Gemini Cloud Voice ready"
              : "Text-first locally (opt in to Gemini Voice if needed)"}
        </p>
      </section>

      {speechNotice ? (
        <div className="mt-3 flex items-center gap-2 rounded-2xl border border-sky-400/25 bg-sky-500/10 px-4 py-2 text-xs text-sky-200">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{speechNotice}</span>
        </div>
      ) : null}

      {/* Inline Consent / Reflection / Desktop Action Prompts (Zero checkboxes; hidden unless active) */}
      {aiInsights.screening?.active ? (
        <div className="mt-3 rounded-2xl border border-teal-400/30 bg-teal-950/35 p-4 text-xs backdrop-blur">
          <div className="flex items-center justify-between text-teal-200">
            <span className="font-semibold uppercase">
              {aiInsights.screening.instrument} Reflection ({aiInsights.screening.current_index + 1}/{aiInsights.screening.total_questions})
            </span>
            <span>Non-diagnostic • Speak or tap</span>
          </div>
          <p className="mt-1.5 text-sm text-white">{aiInsights.screening.current_question}</p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {SCREENING_ANSWERS.map((ans) => (
              <button
                key={ans.value}
                type="button"
                onClick={() => handleAnswerScreening(ans.value)}
                className="rounded-full border border-teal-400/35 bg-teal-500/15 px-3 py-1 text-[11px] font-medium text-teal-100 hover:bg-teal-500/30"
              >
                {ans.label}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {showConsentPrompt ? (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-amber-400/30 bg-amber-950/25 px-4 py-3 text-xs text-amber-100 backdrop-blur">
          <div className="max-w-lg">
            <div className="font-semibold text-amber-200">
              Informed Cloud AI Consent
            </div>
            <p className="mt-0.5 text-slate-300">
              {pendingCloudVoiceReply
                ? `Your browser has no native ${currentLangMeta.label} (${currentLangMeta.speechLocale}) voice. Allow Gemini Cloud Voice & AI (privacy protected) to hear responses spoken clearly.`
                : "Sensitive health details stay strictly on this device unless you consent to Gemini / OpenAI assistance."}
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => handleCloudConsent(true)}
              className="rounded-full bg-teal-400 px-3.5 py-1.5 font-semibold text-slate-950 hover:bg-teal-300"
            >
              Allow Consented Cloud AI
            </button>
            <button
              type="button"
              onClick={() => handleCloudConsent(false)}
              className="rounded-full border border-white/15 bg-slate-900/70 px-3.5 py-1.5 text-slate-200 hover:bg-slate-800"
            >
              Keep Strictly Local
            </button>
          </div>
        </div>
      ) : null}

      {aiInsights.desktopTask && ["proposed", "paused", "running"].includes(aiInsights.desktopTask.state) ? (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-sky-400/30 bg-sky-950/30 px-4 py-3 text-xs text-sky-100 backdrop-blur">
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
              className="rounded-full bg-teal-400 px-3.5 py-1.5 font-semibold text-slate-950 hover:bg-teal-300"
            >
              Yes, Go Ahead
            </button>
            <button
              type="button"
              onClick={() => submitMessage("No, cancel that")}
              className="rounded-full border border-white/15 bg-slate-900/70 px-3.5 py-1.5 text-slate-200 hover:bg-slate-800"
            >
              No / Cancel
            </button>
          </div>
        </div>
      ) : null}

      {/* Breathable Floating Conversation Stream */}
      <div className="mt-4 max-h-[340px] min-h-[160px] space-y-3 overflow-y-auto px-1 py-2">
        {(activeSession?.messages || []).map((msg) => {
          const isUser = msg.role === "user";
          const isSystem = msg.role === "system";
          const hasEmpathyTags =
            !isUser &&
            !isSystem &&
            ((msg.meta?.emotionalConcerns?.length || 0) > 0 || (msg.meta?.practicalStressors?.length || 0) > 0);
          return (
            <div key={msg.id} className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
              <div
                className={`max-w-[85%] rounded-3xl px-4 py-3 text-sm leading-relaxed ${
                  isUser
                    ? "border border-teal-400/25 bg-teal-500/15 text-teal-50"
                    : isSystem
                      ? "border border-amber-400/20 bg-amber-500/10 text-xs text-amber-100"
                      : "border border-white/5 bg-white/[0.04] text-slate-100"
                }`}
              >
                <p className="whitespace-pre-wrap">{msg.text}</p>

                {msg.meta?.clarificationNeeded ? (
                  <div className="mt-2 inline-block rounded-full border border-amber-400/35 bg-amber-500/10 px-2.5 py-0.5 text-[10px] font-medium text-amber-200">
                    Clarification Needed Before Action
                  </div>
                ) : null}

                {hasEmpathyTags ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {(msg.meta.emotionalConcerns || []).map((c) => (
                      <span
                        key={`em_${c}`}
                        className="rounded-full border border-teal-400/25 bg-teal-500/10 px-2 py-0.5 text-[10px] text-teal-200"
                      >
                        {c.replace(/_/g, " ")}
                      </span>
                    ))}
                    {(msg.meta.practicalStressors || []).map((s) => (
                      <span
                        key={`st_${s}`}
                        className="rounded-full border border-indigo-400/25 bg-indigo-500/10 px-2 py-0.5 text-[10px] text-indigo-200"
                      >
                        {s.replace(/_/g, " ")}
                      </span>
                    ))}
                  </div>
                ) : null}

                {msg.meta?.personalizedActivity ? (
                  <p className="mt-2 rounded-2xl border border-emerald-400/20 bg-emerald-950/25 px-3 py-1.5 text-xs text-emerald-100">
                    <strong className="text-emerald-200">Personalized Step:</strong> {msg.meta.personalizedActivity}
                  </p>
                ) : null}

                {msg.meta?.providers?.length > 0 ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {msg.meta.providers.map((prov) => (
                      <button
                        key={prov.provider_id}
                        type="button"
                        onClick={() => onNavigateTab("care")}
                        className="rounded-full border border-teal-400/30 bg-teal-500/10 px-3 py-1 text-left text-[11px] text-teal-100 hover:bg-teal-500/20"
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
                    className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-emerald-400 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-300"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download 1-Page Clinical Summary PDF
                  </a>
                ) : null}

                {!isUser && !isSystem ? (
                  <div className="mt-2 flex items-center gap-3 text-[11px] text-slate-400">
                    <button
                      type="button"
                      onClick={() => speakResponse(msg.spokenText || msg.text, msg.language || currentLang)}
                      className="inline-flex items-center gap-1 text-teal-300 hover:text-teal-200"
                    >
                      <Volume2 className="h-3 w-3" /> Listen
                    </button>
                  </div>
                ) : null}
              </div>
            </div>
          );
        })}
        <div ref={messagesEndRef} />
      </div>

      {/* Optional Minimal Text Input Pill */}
      <form
        onSubmit={handleSend}
        className="mt-3 flex items-center gap-2 rounded-full border border-white/10 bg-slate-900/70 px-3 py-1.5 backdrop-blur-md focus-within:border-teal-400/45"
      >
        <input
          type="text"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          placeholder="Speak above, or share what feels heavy in text..."
          className="flex-1 bg-transparent px-3 py-2 text-sm text-white placeholder-slate-400 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!inputText.trim() || orbState === "thinking"}
          aria-label="Send message"
          className="inline-flex h-9 items-center gap-1.5 rounded-full bg-teal-400 px-4 text-xs font-semibold text-slate-950 transition hover:bg-teal-300 disabled:opacity-40"
        >
          <Send className="h-3.5 w-3.5" />
          Send
        </button>
      </form>

      {/* Hidden Slide-Over Drawer for Sessions, Reflections & Secondary Care Context */}
      {toolsDrawerOpen ? (
        <div className="fixed inset-0 z-40 flex justify-start bg-slate-950/65 backdrop-blur-sm">
          <div className="flex h-full w-full max-w-sm flex-col gap-4 overflow-y-auto border-r border-white/10 bg-[#071121] p-5 shadow-2xl">
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <div>
                <h2 className="text-sm font-semibold text-white">Sessions &amp; Care Tools</h2>
                <p className="text-[11px] text-slate-400">
                  Local ID: <span className="font-mono text-teal-300">{activeSession?.sessionId}</span>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setToolsDrawerOpen(false)}
                aria-label="Close sessions drawer"
                className="rounded-full p-1.5 text-slate-400 hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Anonymous Sessions */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-teal-200">Anonymous Sessions</span>
                <button
                  type="button"
                  onClick={() => onNewSession()}
                  className="inline-flex items-center gap-1 rounded-full bg-teal-500/20 px-2.5 py-1 text-xs font-medium text-teal-200 hover:bg-teal-500/30"
                >
                  <Plus className="h-3.5 w-3.5" /> New
                </button>
              </div>
              <input
                type="text"
                value={activeSession?.patientAlias || ""}
                onChange={(e) => onUpdateAlias(e.target.value)}
                placeholder="Optional local alias (e.g., Meera)"
                className="w-full rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs text-slate-100 focus:border-teal-400 focus:outline-none"
              />
              <div className="max-h-44 space-y-1.5 overflow-y-auto">
                {sessions.map((s) => {
                  const active = s.sessionId === activeSession?.sessionId;
                  return (
                    <div
                      key={s.sessionId}
                      className={`flex items-center justify-between rounded-xl border px-3 py-2 text-xs ${
                        active
                          ? "border-teal-400/50 bg-teal-500/15 text-teal-100"
                          : "border-slate-800 bg-slate-900/40 text-slate-300"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          onSelectSession(s.sessionId);
                          setToolsDrawerOpen(false);
                        }}
                        className="flex flex-1 items-center gap-2 text-left"
                      >
                        <MessageSquare className="h-3.5 w-3.5 shrink-0 text-teal-300" />
                        <span className="truncate font-medium">{s.label}</span>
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

            {/* Optional Self Check-Ins & Communication Style */}
            <div className="space-y-2 rounded-2xl border border-white/10 bg-white/[0.03] p-3.5 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-teal-200">
                <ClipboardList className="h-4 w-4" />
                Optional Reflection &amp; Pace
              </div>
              <p className="text-[11px] text-slate-300">
                Pace: <strong className="text-teal-200">{DISC_LABELS[aiInsights.discStyle] || aiInsights.discStyle}</strong>
              </p>
              {services?.ai?.available ? (
                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => handleStartScreening("phq9")}
                    className="rounded-full border border-teal-400/35 bg-teal-500/15 px-3 py-1 text-[11px] font-medium text-teal-100 hover:bg-teal-500/25"
                  >
                    PHQ-9 Check-In
                  </button>
                  <button
                    type="button"
                    onClick={() => handleStartScreening("gad7")}
                    className="rounded-full border border-cyan-400/35 bg-cyan-500/15 px-3 py-1 text-[11px] font-medium text-cyan-100 hover:bg-cyan-500/25"
                  >
                    GAD-7 Check-In
                  </button>
                </div>
              ) : null}
            </div>

            {/* SafeBridge Cue */}
            {nextContext?.next_activity ? (
              <div className="rounded-2xl border border-cyan-500/25 bg-cyan-950/25 p-3.5 text-xs">
                <div className="flex items-center gap-1.5 font-semibold text-cyan-200">
                  <Sparkles className="h-4 w-4" />
                  SafeBridge Next Cue
                </div>
                <p className="mt-1 text-slate-200">{nextContext.conversation_prompt}</p>
                {nextContext.reminder_time ? (
                  <span className="mt-2 inline-flex items-center gap-1 rounded-full bg-cyan-500/15 px-2 py-0.5 text-[11px] text-cyan-200">
                    <Moon className="h-3 w-3" /> {nextContext.reminder_time}
                  </span>
                ) : null}
                <button
                  type="button"
                  onClick={() => {
                    setToolsDrawerOpen(false);
                    onNavigateTab("safebridge");
                  }}
                  className="mt-2 block text-teal-300 underline hover:text-teal-200"
                >
                  Open SafeBridge Plan
                </button>
              </div>
            ) : null}

            {/* Support Shortcut */}
            <button
              type="button"
              onClick={() => {
                setToolsDrawerOpen(false);
                onOpenEscalation([], "Immediate support requested from Sanctuary.");
              }}
              className="mt-auto inline-flex items-center justify-center gap-1.5 rounded-full border border-rose-500/40 bg-rose-500/15 px-4 py-2 text-xs font-medium text-rose-100 hover:bg-rose-500/25"
            >
              <ShieldAlert className="h-3.5 w-3.5" /> Confidential Support 14416
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
