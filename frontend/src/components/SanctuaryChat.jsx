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
  D: "Direct & Brief",
  I: "Warm & Conversational",
  S: "Calm & Unhurried",
  C: "Clear & Structured",
};

function isComputerActivityRequest(rawText) {
  const t = String(rawText || "").trim().toLowerCase();
  if (!t) return false;
  // Never route clinical distress, emotional counseling, healthcare care-seeking, or basic wellness via desktop planner.
  if (
    /\b(suicide|kill myself|end my life|hurt myself|harm myself|hopeless|hospital|clinic|appointment|safebridge|handoff|phq|gad|check-in|feel anxious|feel stressed|feeling overwhelmed)\b/i.test(
      t
    )
  ) {
    return false;
  }
  return (
    /\b(java|python|dsa|dbms|os|calculus|physics|chemistry)\s+(exam|revision|notes)\b/i.test(t) ||
    /\bcreate\s+(?:a\s+)?.*revision\s+schedule\b/i.test(t) ||
    /\bexam\s+tomorrow.*prepare\b/i.test(t) ||
    /\b(?:find|search|summarize|organize)\b.*\b(?:study files|java files|study materials|revision guide)\b/i.test(t) ||
    /\b(?:run|start)\s+(?:good morning|study mode|focus mode|night mode)\s*(?:routine)?\b/i.test(t) ||
    /\b(?:system telemetry|cpu and ram|battery status|analyze my screen|visible error on screen|summarize wikipedia)\b/i.test(
      t
    )
  );
}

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
  const [nextContext, setNextContext] = useState(null);
  const [breakBanner, setBreakBanner] = useState(null);
  const [agentPlan, setAgentPlan] = useState(null);
  const [agentBusy, setAgentBusy] = useState(false);
  const [backendAvatar, setBackendAvatar] = useState({ statusMessage: "", progressPercent: 0 });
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

  const voiceSessionRef = useRef(voiceSessionActive);
  const micMutedRef = useRef(micMuted);
  const autoSpeakRef = useRef(autoSpeak);
  const orbStateRef = useRef(orbState);
  const agentPlanRef = useRef(agentPlan);
  const currentLangRef = useRef(activeSession?.language || "en");
  const cloudConsentRef = useRef(aiInsights.cloudConsentGranted);

  const currentLang = activeSession?.language || "en";
  const currentLangMeta = SUPPORTED_LANGUAGES.find((l) => l.code === currentLang) || SUPPORTED_LANGUAGES[0];
  const langCaps = speechCaps.voicesByLang?.[currentLang] || {};

  useEffect(() => {
    setSpeechCaps(getSpeechCapabilities());
    return subscribeVoicesChanged((nextCaps) => {
      setSpeechCaps(nextCaps);
    });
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

  useEffect(() => {
    return () => {
      clearScheduledResume();
      stopSpeechRecognition(recognitionRef.current, { abort: true });
      stopSpeaking();
    };
  }, [clearScheduledResume]);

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
          // optional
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
          // new anonymous session
        }
      }
    }
    loadSessionContext();
    return () => {
      cancelled = true;
    };
  }, [api, services?.healthcare?.available, services?.desktop?.available, services?.ai?.available, activeSession?.sessionId]);

  useEffect(() => {
    if (!services?.ai?.available || !activeSession?.sessionId || !api.getAvatarStreamUrl) return;
    if (typeof EventSource === "undefined") return;

    let es = null;
    try {
      es = new EventSource(api.getAvatarStreamUrl(activeSession.sessionId));
      es.addEventListener("avatar_state", (ev) => {
        try {
          const data = JSON.parse(ev.data || "{}");
          if (data.status_message !== undefined) {
            setBackendAvatar({
              statusMessage: data.status_message || "",
              progressPercent: Number(data.progress_percent || 0),
            });
          }
          const st = data.state;
          if (
            ["planning", "awaiting_approval", "executing", "completed", "failed", "paused", "waiting_for_user"].includes(
              st
            ) &&
            orbStateRef.current !== "listening" &&
            orbStateRef.current !== "speaking"
          ) {
            setOrbState(st);
          }
        } catch {
          // Ignore malformed event frames gracefully
        }
      });
    } catch {
      // Fallback polling remains available via desktop panel / manual actions
    }
    return () => {
      try {
        es?.close?.();
      } catch {
        // Ignore stream close errors
      }
    };
  }, [api, services?.ai?.available, activeSession?.sessionId]);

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
            setInterimText(isLikelySelfEcho(interim) ? "" : interim);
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
          setOrbState((prev) => {
            if (prev === "escalation") return "escalation";
            if (agentPlanRef.current?.status === "awaiting_approval") return "awaiting_approval";
            return "idle";
          });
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
    const caps = getSpeechCapabilities();
    setSpeechCaps(caps);

    const meta = SUPPORTED_LANGUAGES.find((l) => l.code === nextLang) || SUPPORTED_LANGUAGES[0];
    const voiceInfo = caps.voicesByLang?.[nextLang];
    if (!voiceInfo?.ttsVoiceAvailable && !cloudConsentRef.current) {
      setSpeechNotice(
        `Switched to ${meta.label} (${meta.speechLocale}). No native browser voice detected; allow Gemini Cloud Voice for spoken output.`
      );
    } else {
      setSpeechNotice("");
    }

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

      if (services?.ai?.available && api.planAgentTask && isComputerActivityRequest(trimmed)) {
        try {
          const plan = await api.planAgentTask({
            sessionId: activeSession.sessionId,
            command: trimmed,
            language: currentLangRef.current,
          });
          setAgentPlan(plan);
          if (plan.status === "escalated_for_safety") {
            setOrbState("waiting_for_user");
            const crisisMsg =
              (plan.errors && plan.errors[0]) ||
              "Tele-MANAS 14416 and Emergency 112 are ready for immediate human support.";
            onAppendMessage({
              role: "assistant",
              text: crisisMsg,
              language: currentLangRef.current,
              source: "agent_safety",
            });
            onOpenEscalation([], crisisMsg);
            speakResponse(crisisMsg, currentLangRef.current, { haltAutoResume: true });
            return;
          }
          setOrbState("awaiting_approval");
          const summary =
            plan.pending_permissions?.human_summary ||
            `Prepared ${plan.total_steps || 1}-step workspace plan awaiting your approval.`;
          const reply = `I have prepared an approval-gated plan: ${summary}. Nothing runs until you approve.`;
          onAppendMessage({
            role: "assistant",
            text: reply,
            language: currentLangRef.current,
            source: "agent_planner",
          });
          speakResponse(reply, currentLangRef.current);
          return;
        } catch {
          // Fall through cleanly to normal conversational AI orchestrator on planner error
        }
      }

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
          // handled below
        }
      }

      const offlineNotice = triage
        ? `SafeBridge check recorded (severity: ${triage.severity}). ${triage.guidance} Note: AI Engine (port 8002) is currently offline, so live AI conversational generation is unavailable.`
        : "AI Engine (port 8002) is currently offline. SafeBridge triage, care discovery, check-ins, and handoff tools remain available in navigation above.";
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

  useEffect(() => {
    agentPlanRef.current = agentPlan;
  }, [agentPlan]);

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
      setSpeechNotice("Microphone muted. Voice output remains active unless muted separately.");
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

  const messages = activeSession?.messages || [];

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Compact Left Column: 3D Voice Companion Avatar + Sessions */}
        <aside className="space-y-4 lg:col-span-4">
          <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5 shadow-2xs">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-[#1F2923]">AURA Companion</h2>
                <p className="text-[11px] text-[#525E57]">
                  {currentLangMeta.speechLocale} •{" "}
                  {langCaps.ttsVoiceAvailable
                    ? `Local voice ready`
                    : aiInsights.cloudConsentGranted
                      ? "Gemini Cloud Voice ready"
                      : "On-device mode"}
                </p>
              </div>
              <span className="rounded-full bg-[#E9F0EA] px-2.5 py-0.5 text-[11px] font-semibold text-[#1F4D36]">
                {aiModeBadge}
              </span>
            </div>

            <div className="mt-2 flex justify-center">
              <VoiceOrb
                state={orbState}
                recognitionSupported={speechCaps.recognitionSupported}
                micMuted={micMuted}
                voiceSessionActive={voiceSessionActive}
                speechSourceLabel={speechSourceLabel}
                backendStatusLabel={backendAvatar.statusMessage}
                progressPercent={backendAvatar.progressPercent}
                onToggleListen={handleToggleListen}
                interimTranscript={interimText}
              />
            </div>

            <div className="mt-4 flex flex-wrap justify-center gap-1.5">
              <button
                type="button"
                onClick={handleToggleMute}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer ${
                  micMuted
                    ? "border-amber-300 bg-amber-50 text-amber-800"
                    : "border-[#E5E3D8] bg-[#FAF8F2] text-[#1F2923] hover:bg-[#E9F0EA]"
                }`}
              >
                {micMuted ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5 text-[#1F4D36]" />}
                {micMuted ? "Mic Muted" : "Mute Mic"}
              </button>

              <button
                type="button"
                onClick={handleCancelOrInterrupt}
                className="inline-flex items-center gap-1 rounded-lg border border-[#E5E3D8] bg-[#FAF8F2] px-2.5 py-1.5 text-xs font-medium text-[#1F2923] hover:border-rose-300 hover:text-rose-800 cursor-pointer"
              >
                <Square className="h-3 w-3 text-rose-700" />
                {orbState === "speaking" ? "Interrupt" : "Stop Voice"}
              </button>

              <button
                type="button"
                onClick={() => {
                  if (autoSpeak) stopSpeaking();
                  setAutoSpeak((v) => !v);
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-[#E5E3D8] bg-[#FAF8F2] px-2.5 py-1.5 text-xs font-medium text-[#1F2923] hover:bg-[#E9F0EA] cursor-pointer"
              >
                {autoSpeak ? <Volume2 className="h-3.5 w-3.5 text-[#1F4D36]" /> : <VolumeX className="h-3.5 w-3.5 text-stone-500" />}
                {autoSpeak ? "Voice Reply On" : "Voice Reply Muted"}
              </button>
            </div>
          </div>

          {/* Anonymous Sessions Card */}
          <div className="rounded-2xl border border-[#E5E3D8] bg-white p-4 shadow-2xs">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold text-[#1F2923]">Anonymous Sessions</h3>
              <button
                type="button"
                onClick={() => onNewSession()}
                className="inline-flex items-center gap-1 rounded-lg bg-[#E9F0EA] px-2.5 py-1 text-xs font-semibold text-[#1F4D36] hover:bg-[#D6E5D8] cursor-pointer"
              >
                <Plus className="h-3.5 w-3.5" /> New
              </button>
            </div>
            <p className="mt-0.5 text-[11px] text-[#525E57]">
              No registration required. Stored locally only.
            </p>
            <input
              type="text"
              value={activeSession?.patientAlias || ""}
              onChange={(e) => onUpdateAlias(e.target.value)}
              placeholder="Optional local alias (e.g., Meera)"
              className="mt-2.5 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-1.5 text-xs text-[#1F2923] placeholder-stone-400 focus:border-[#1F4D36] focus:outline-none"
            />
            <div className="mt-2.5 max-h-36 space-y-1.5 overflow-y-auto pr-1">
              {sessions.map((s) => {
                const active = s.sessionId === activeSession?.sessionId;
                return (
                  <div
                    key={s.sessionId}
                    className={`flex items-center justify-between rounded-xl border px-3 py-2 text-xs ${
                      active
                        ? "border-[#1F4D36]/40 bg-[#E9F0EA] text-[#1F2923]"
                        : "border-[#E5E3D8] bg-[#FAF8F2] text-[#525E57]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectSession(s.sessionId)}
                      className="flex flex-1 items-center gap-2 text-left cursor-pointer"
                    >
                      <MessageSquare className="h-3.5 w-3.5 shrink-0 text-[#1F4D36]" />
                      <span className="truncate font-medium">{s.label}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onDeleteSession(s.sessionId)}
                      aria-label={`Delete ${s.label}`}
                      className="ml-2 rounded p-1 text-stone-400 hover:bg-rose-50 hover:text-rose-700 cursor-pointer"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Optional Self Check-Ins & SafeBridge Cue */}
          <div className="rounded-2xl border border-[#E5E3D8] bg-white p-4 text-xs shadow-2xs">
            <div className="flex items-center gap-1.5 font-semibold text-[#1F2923]">
              <ClipboardList className="h-4 w-4 text-[#1F4D36]" />
              Optional Reflection &amp; Pacing
            </div>
            <p className="mt-1 text-[11px] text-[#525E57]">
              Pace preference: <strong className="text-[#1F2923]">{DISC_LABELS[aiInsights.discStyle] || aiInsights.discStyle}</strong>
            </p>
            {services?.ai?.available ? (
              <div className="mt-2.5 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => handleStartScreening("phq9")}
                  className="rounded-lg border border-[#D4DFD5] bg-[#F2F6F2] px-2.5 py-1 text-[11px] font-semibold text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
                >
                  PHQ-9 Check-In
                </button>
                <button
                  type="button"
                  onClick={() => handleStartScreening("gad7")}
                  className="rounded-lg border border-[#D4DFD5] bg-[#F2F6F2] px-2.5 py-1 text-[11px] font-semibold text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
                >
                  GAD-7 Check-In
                </button>
              </div>
            ) : null}

            {nextContext?.next_activity ? (
              <div className="mt-3 rounded-xl border border-[#D4DFD5] bg-[#FAF8F2] p-3">
                <div className="flex items-center gap-1.5 font-semibold text-[#1F4D36]">
                  <Sparkles className="h-3.5 w-3.5" />
                  SafeBridge Next Prompt
                </div>
                <p className="mt-1 text-[11px] text-[#4B5850]">{nextContext.conversation_prompt}</p>
                {nextContext.reminder_time ? (
                  <span className="mt-1.5 inline-flex items-center gap-1 text-[10px] font-medium text-[#525E57]">
                    <Moon className="h-3 w-3" /> Reminder {nextContext.reminder_time}
                  </span>
                ) : null}
                <button
                  type="button"
                  onClick={() => onNavigateTab("safebridge")}
                  className="mt-1.5 block font-semibold text-[#1F4D36] underline cursor-pointer"
                >
                  Open SafeBridge Plan
                </button>
              </div>
            ) : null}
          </div>
        </aside>

        {/* Right Main Column: Clean ChatGPT-Style Conversation Workspace */}
        <section className="flex flex-col rounded-2xl border border-[#E5E3D8] bg-white p-4 shadow-2xs sm:p-6 lg:col-span-8">
          {/* Conversation Top Strip */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E5E3D8] pb-3.5">
            <div>
              <h2 className="text-base font-semibold text-[#1F2923]">AURA Sanctuary</h2>
              <p className="text-xs text-[#525E57]">
                Confidential conversation • Select language or speak freely
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Language selector">
              {SUPPORTED_LANGUAGES.map((lang) => {
                const selected = currentLang === lang.code;
                return (
                  <button
                    key={lang.code}
                    type="button"
                    onClick={() => handleLanguageChange(lang.code)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition cursor-pointer ${
                      selected
                        ? "border-[#1F4D36] bg-[#1F4D36] text-white"
                        : "border-[#E5E3D8] bg-[#FAF8F2] text-[#4B5850] hover:border-[#A9C2AE]"
                    }`}
                  >
                    {lang.nativeLabel}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Alerts / Consents / Reflections (Hidden unless triggered) */}
          <div className="mt-3 space-y-2.5">
            {speechNotice ? (
              <div className="flex items-center gap-2 rounded-xl border border-[#CBD5CC] bg-[#F2F6F2] px-3.5 py-2 text-xs text-[#1F2923]">
                <AlertCircle className="h-4 w-4 shrink-0 text-[#1F4D36]" />
                <span>{speechNotice}</span>
              </div>
            ) : null}

            {breakBanner &&
            (breakBanner.break_recommended ||
              breakBanner.conversation_paused ||
              breakBanner.state === "on_break" ||
              breakBanner.state === "awaiting_patient_response") ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-950">
                <span className="inline-flex items-center gap-2">
                  <Coffee className="h-4 w-4 text-amber-700" />
                  {breakBanner.voice_prompt || "You have been focusing steadily — consider a calm 5-minute break."}
                </span>
                <div className="flex items-center gap-2">
                  {breakBanner.awaiting_patient_response ? (
                    <button
                      type="button"
                      onClick={() => submitMessage("I'm back and ready to continue calmly")}
                      className="rounded-lg bg-[#1F4D36] px-2.5 py-1 font-semibold text-white cursor-pointer"
                    >
                      Resume Session
                    </button>
                  ) : breakBanner.break_recommended ? (
                    <button
                      type="button"
                      onClick={() => submitMessage("Start a 5 minute break")}
                      className="rounded-lg bg-amber-700 px-2.5 py-1 font-semibold text-white cursor-pointer"
                    >
                      Start 5m Break
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => onNavigateTab("desktop")}
                    className="rounded-lg border border-amber-300 bg-white px-2.5 py-1 font-medium text-amber-900 cursor-pointer"
                  >
                    Manage Break
                  </button>
                </div>
              </div>
            ) : null}

            {aiInsights.screening?.active ? (
              <div className="rounded-xl border border-[#A9C2AE] bg-[#F2F6F2] p-4 text-xs">
                <div className="flex items-center justify-between text-[#1F4D36]">
                  <span className="font-semibold uppercase">
                    {aiInsights.screening.instrument} Optional Self-Reflection ({aiInsights.screening.current_index + 1}/
                    {aiInsights.screening.total_questions})
                  </span>
                  <span>Non-diagnostic • Speak or tap</span>
                </div>
                <p className="mt-1.5 text-sm font-medium text-[#1F2923]">
                  {aiInsights.screening.current_question}
                </p>
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {SCREENING_ANSWERS.map((ans) => (
                    <button
                      key={ans.value}
                      type="button"
                      onClick={() => handleAnswerScreening(ans.value)}
                      className="rounded-lg border border-[#1F4D36]/30 bg-white px-3 py-1 text-[11px] font-semibold text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
                    >
                      {ans.label}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            {showConsentPrompt ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50/80 px-4 py-3 text-xs text-[#1F2923]">
                <div className="max-w-lg">
                  <div className="font-semibold text-amber-900">Informed Cloud AI Consent</div>
                  <p className="mt-0.5 text-[#4B5850]">
                    {pendingCloudVoiceReply
                      ? `Your browser lacks a native ${currentLangMeta.label} (${currentLangMeta.speechLocale}) voice. Allow Gemini Cloud Voice & AI (privacy protected) to hear responses aloud.`
                      : "Sensitive health details stay strictly on this device unless you consent to Gemini / OpenAI assistance."}
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => handleCloudConsent(true)}
                    className="rounded-lg bg-[#1F4D36] px-3 py-1.5 font-semibold text-white hover:bg-[#163827] cursor-pointer"
                  >
                    Allow Consented Cloud AI
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCloudConsent(false)}
                    className="rounded-lg border border-[#D5D3C7] bg-white px-3 py-1.5 font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
                  >
                    Keep Strictly Local
                  </button>
                </div>
              </div>
            ) : null}

            {agentPlan ? (
              <div className="rounded-xl border border-[#1F4D36]/40 bg-[#F2F6F2] px-4 py-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 font-semibold text-[#1F4D36]">
                    <MonitorCheck className="h-4 w-4" />
                    Agent Activity Plan ({agentPlan.status} • {agentPlan.progress_percent || 0}%)
                  </div>
                  <span className="font-mono text-[10px] text-[#525E57]">
                    {agentPlan.model_used || "rule_based_fallback"}
                  </span>
                </div>
                <p className="mt-1 font-medium text-[#1F2923]">{agentPlan.current_goal}</p>
                {Array.isArray(agentPlan.proposed_plan) && agentPlan.proposed_plan.length > 0 ? (
                  <ol className="mt-1.5 list-inside list-decimal space-y-0.5 text-[#4B5850]">
                    {agentPlan.proposed_plan.map((st) => (
                      <li key={st.step_index}>{st.description}</li>
                    ))}
                  </ol>
                ) : null}
                {agentPlan.errors?.length > 0 ? (
                  <p className="mt-1.5 font-medium text-rose-800">{agentPlan.errors[0]}</p>
                ) : null}
                {agentPlan.verification_passed ? (
                  <p className="mt-1.5 font-semibold text-[#1F4D36]">
                    Verified {agentPlan.completed_actions?.length || 0} completed steps cleanly.
                  </p>
                ) : null}
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {agentPlan.status === "awaiting_approval" ? (
                    <>
                      <button
                        type="button"
                        disabled={agentBusy}
                        onClick={async () => {
                          setAgentBusy(true);
                          try {
                            const res = await api.approveAgentPlan({
                              planId: agentPlan.plan_id,
                              sessionId: agentPlan.session_id,
                              approvalToken: agentPlan.pending_permissions?.approval_token,
                            });
                            setAgentPlan(res);
                            setOrbState(res.status === "completed" ? "completed" : "failed");
                            onAppendMessage({
                              role: "assistant",
                              text: res.verification_passed
                                ? `Completed and verified all ${res.completed_actions?.length || 0} steps for "${res.current_goal}".`
                                : res.errors?.[0] || "Agent execution finished with issues.",
                              language: currentLangRef.current,
                              source: "agent_execution",
                            });
                          } catch (err) {
                            setSpeechNotice(err.message);
                          } finally {
                            setAgentBusy(false);
                          }
                        }}
                        className="rounded-lg bg-[#1F4D36] px-3 py-1.5 font-semibold text-white hover:bg-[#163827] disabled:opacity-50 cursor-pointer"
                      >
                        Approve &amp; Execute
                      </button>
                      <button
                        type="button"
                        disabled={agentBusy}
                        onClick={async () => {
                          setAgentBusy(true);
                          try {
                            const res = await api.rejectAgentPlan({
                              planId: agentPlan.plan_id,
                              sessionId: agentPlan.session_id,
                              approvalToken: agentPlan.pending_permissions?.approval_token,
                              reason: "Declined in conversation",
                            });
                            setAgentPlan(res);
                            setOrbState("idle");
                          } catch (err) {
                            setSpeechNotice(err.message);
                          } finally {
                            setAgentBusy(false);
                          }
                        }}
                        className="rounded-lg border border-rose-300 bg-white px-3 py-1.5 font-medium text-rose-800 hover:bg-rose-50 cursor-pointer"
                      >
                        Reject
                      </button>
                    </>
                  ) : null}
                  {["awaiting_approval", "executing"].includes(agentPlan.status) ? (
                    <button
                      type="button"
                      disabled={agentBusy}
                      onClick={async () => {
                        setAgentBusy(true);
                        try {
                          const res = await api.pauseAgentPlan({
                            planId: agentPlan.plan_id,
                            sessionId: agentPlan.session_id,
                            approvalToken: agentPlan.pending_permissions?.approval_token,
                          });
                          setAgentPlan(res);
                          setOrbState("paused");
                        } catch (err) {
                          setSpeechNotice(err.message);
                        } finally {
                          setAgentBusy(false);
                        }
                      }}
                      className="rounded-lg border border-[#D5D3C7] bg-white px-3 py-1.5 font-medium text-[#1F2923] cursor-pointer"
                    >
                      Pause
                    </button>
                  ) : null}
                  {agentPlan.status === "paused" ? (
                    <button
                      type="button"
                      disabled={agentBusy}
                      onClick={async () => {
                        setAgentBusy(true);
                        try {
                          const res = await api.resumeAgentPlan({
                            planId: agentPlan.plan_id,
                            sessionId: agentPlan.session_id,
                            approvalToken: agentPlan.pending_permissions?.approval_token,
                          });
                          setAgentPlan(res);
                          setOrbState(res.status === "completed" ? "completed" : "idle");
                        } catch (err) {
                          setSpeechNotice(err.message);
                        } finally {
                          setAgentBusy(false);
                        }
                      }}
                      className="rounded-lg bg-[#1F4D36] px-3 py-1.5 font-semibold text-white cursor-pointer"
                    >
                      Resume
                    </button>
                  ) : null}
                  {["awaiting_approval", "paused", "executing"].includes(agentPlan.status) ? (
                    <button
                      type="button"
                      disabled={agentBusy}
                      onClick={async () => {
                        setAgentBusy(true);
                        try {
                          const res = await api.cancelAgentPlan({
                            planId: agentPlan.plan_id,
                            sessionId: agentPlan.session_id,
                            approvalToken: agentPlan.pending_permissions?.approval_token,
                          });
                          setAgentPlan(res);
                          setOrbState("idle");
                        } catch (err) {
                          setSpeechNotice(err.message);
                        } finally {
                          setAgentBusy(false);
                        }
                      }}
                      className="rounded-lg border border-[#D5D3C7] bg-white px-3 py-1.5 font-medium text-[#525E57] cursor-pointer"
                    >
                      Cancel Plan
                    </button>
                  ) : null}
                </div>
              </div>
            ) : null}

            {aiInsights.desktopTask && ["proposed", "paused", "running"].includes(aiInsights.desktopTask.state) ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#A9C2AE] bg-[#F2F6F2] px-4 py-3 text-xs">
                <div>
                  <div className="flex items-center gap-1.5 font-semibold text-[#1F4D36]">
                    <MonitorCheck className="h-4 w-4" />
                    Desktop Consent Request ({aiInsights.desktopTask.state})
                  </div>
                  <p className="mt-0.5 text-[#1F2923]">{aiInsights.desktopTask.human_summary}</p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => submitMessage("Yes, go ahead")}
                    className="rounded-lg bg-[#1F4D36] px-3 py-1.5 font-semibold text-white hover:bg-[#163827] cursor-pointer"
                  >
                    Yes, Go Ahead
                  </button>
                  <button
                    type="button"
                    onClick={() => submitMessage("No, cancel that")}
                    className="rounded-lg border border-[#D5D3C7] bg-white px-3 py-1.5 font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
                  >
                    No / Cancel
                  </button>
                </div>
              </div>
            ) : null}
          </div>

          {/* Scrollable Message History */}
          <div className="mt-3 flex-1 space-y-3 overflow-y-auto rounded-2xl border border-[#E5E3D8] bg-[#FAF8F2]/75 p-4 min-h-[340px] max-h-[480px]">
            {messages.map((msg) => {
              const isUser = msg.role === "user";
              const isSystem = msg.role === "system";
              const hasEmpathyTags =
                !isUser &&
                !isSystem &&
                ((msg.meta?.emotionalConcerns?.length || 0) > 0 || (msg.meta?.practicalStressors?.length || 0) > 0);
              return (
                <div key={msg.id} className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
                  <span className="mb-1 px-1 text-[10px] font-semibold tracking-wide text-[#525E57] uppercase">
                    {isUser ? "You" : isSystem ? "AURA Privacy & Status" : "AURA"}
                  </span>
                  <div
                    className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                      isUser
                        ? "border border-[#C9DEC9] bg-[#E9F0EA] text-[#1F2923]"
                        : isSystem
                          ? "border border-amber-300 bg-amber-50 text-xs text-amber-950"
                          : "border border-[#E5E3D8] bg-white text-[#1F2923] shadow-2xs"
                    }`}
                  >
                    <p className="whitespace-pre-wrap">{msg.text}</p>

                    {msg.meta?.clarificationNeeded ? (
                      <div className="mt-2 inline-block rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                        Clarification Needed Before Action
                      </div>
                    ) : null}

                    {hasEmpathyTags ? (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {(msg.meta.emotionalConcerns || []).map((c) => (
                          <span
                            key={`em_${c}`}
                            className="rounded-full border border-[#D4DFD5] bg-[#F2F6F2] px-2.5 py-0.5 text-[10px] font-medium text-[#1F4D36]"
                          >
                            {c.replace(/_/g, " ")}
                          </span>
                        ))}
                        {(msg.meta.practicalStressors || []).map((s) => (
                          <span
                            key={`st_${s}`}
                            className="rounded-full border border-[#E5E3D8] bg-[#FAF8F2] px-2.5 py-0.5 text-[10px] font-medium text-[#525E57]"
                          >
                            {s.replace(/_/g, " ")}
                          </span>
                        ))}
                      </div>
                    ) : null}

                    {msg.meta?.personalizedActivity ? (
                      <div className="mt-2.5 rounded-xl border border-[#D4DFD5] bg-[#F2F6F2] px-3 py-2 text-xs text-[#1F2923]">
                        <strong className="text-[#1F4D36]">Personalized Step:</strong> {msg.meta.personalizedActivity}
                      </div>
                    ) : null}

                    {msg.meta?.providers?.length > 0 ? (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {msg.meta.providers.map((prov) => (
                          <button
                            key={prov.provider_id}
                            type="button"
                            onClick={() => onNavigateTab("care")}
                            className="rounded-lg border border-[#1F4D36]/25 bg-[#F2F6F2] px-3 py-1 text-left text-[11px] font-medium text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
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
                        className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-[#1F4D36] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#163827]"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Download 1-Page Clinical Summary PDF
                      </a>
                    ) : null}

                    {!isUser && !isSystem ? (
                      <div className="mt-2 flex items-center gap-3 text-[11px] text-[#525E57]">
                        <button
                          type="button"
                          onClick={() => speakResponse(msg.spokenText || msg.text, msg.language || currentLang)}
                          className="inline-flex items-center gap-1 font-semibold text-[#1F4D36] hover:underline cursor-pointer"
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

          {/* Text Input Area */}
          <form onSubmit={handleSend} className="mt-3 flex gap-2">
            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="Share what feels heavy, ask for care options, or speak using the companion..."
              className="flex-1 rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-4 py-3 text-sm text-[#1F2923] placeholder-stone-400 focus:border-[#1F4D36] focus:bg-white focus:outline-none"
            />
            <button
              type="submit"
              disabled={!inputText.trim() || orbState === "thinking"}
              aria-label="Send message"
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#1F4D36] px-5 py-3 text-sm font-semibold text-white transition hover:bg-[#163827] disabled:opacity-45 cursor-pointer"
            >
              <Send className="h-4 w-4" />
              Send
            </button>
          </form>

          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#525E57]">
            <span>Non-diagnostic supportive companion. Press Ctrl+Shift+H anytime for Quick Cloak.</span>
            <button
              type="button"
              onClick={() => onOpenEscalation([], "Immediate support requested from Sanctuary.")}
              className="inline-flex items-center gap-1 font-semibold text-[#9F1239] hover:underline cursor-pointer"
            >
              <ShieldAlert className="h-3 w-3" /> Support 14416 / 112
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
