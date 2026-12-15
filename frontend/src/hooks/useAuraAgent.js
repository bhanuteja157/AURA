import { useCallback, useEffect, useRef, useState } from "react";
import {
  getAudioMetrics,
  getSpeechCapabilities,
  isLikelySelfEcho,
  speakWithFallback,
  startSpeechRecognition,
  stopAllVoiceAudio,
  stopSpeaking,
  stopSpeechRecognition,
  subscribeVoicesChanged,
} from "../services/speechService";

export const ALLOWED_AGENT_PAGES = new Set([
  "home",
  "talk",
  "care",
  "safebridge",
  "resources",
  "desktop",
  "handoff",
  "settings",
  "cloak",
]);

export const ALLOWED_WEBSITE_ACTIONS = new Set([
  "navigate_page",
  "discover_providers",
  "prepare_appointment",
  "confirm_appointment",
  "list_appointments",
  "cancel_appointment",
  "reschedule_appointment",
  "get_safebridge_plan",
  "record_daily_checkin",
  "start_screening",
  "prepare_clinical_handoff",
  "open_wellbeing_resource",
  "activate_quick_cloak",
]);

export function useAuraAgent({
  api,
  services,
  activeSession,
  onAppendMessage,
  onSetLanguage,
  onNavigate,
  onActivateCloak,
  onOpenEscalation,
  onPlanSelected,
  cloaked,
}) {
  const sessionId = activeSession?.sessionId || "anon_local";
  const language = activeSession?.language || "en";
  const messages = activeSession?.messages || [];

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [voiceState, setVoiceState] = useState("idle"); // idle | listening | thinking | speaking
  const [voiceSessionActive, setVoiceSessionActive] = useState(false);
  const [muted, setMuted] = useState(false);
  const [audioLevel, setAudioLevel] = useState(0);
  const [speechStatus, setSpeechStatus] = useState("");
  const [cloudConsentGranted, setCloudConsentGranted] = useState(false);
  const [pendingCloudVoiceReply, setPendingCloudVoiceReply] = useState(null);
  const [pendingConfirmation, setPendingConfirmation] = useState(null);
  const [actionBanner, setActionBanner] = useState(null);
  const [caps, setCaps] = useState(() => getSpeechCapabilities(language));
  const [agentCareState, setAgentCareState] = useState({
    providers: null,
    providerFilters: null,
    appointments: null,
    latestAppointment: null,
    safebridgeBundle: null,
    handoffDraft: null,
    resourceTopic: "general",
    refreshSeq: 0,
  });

  const lastSpokenRef = useRef({ text: "", endedAt: 0 });
  const recognitionRef = useRef(null);
  const mountedRef = useRef(true);
  const voiceSessionRef = useRef(false);
  const mutedRef = useRef(false);
  const cloudConsentRef = useRef(cloudConsentGranted);
  const languageRef = useRef(language);
  const submitRef = useRef(null);

  useEffect(() => {
    voiceSessionRef.current = voiceSessionActive;
  }, [voiceSessionActive]);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    cloudConsentRef.current = cloudConsentGranted;
  }, [cloudConsentGranted]);

  useEffect(() => {
    languageRef.current = language;
    setCaps(getSpeechCapabilities(language));
  }, [language]);

  useEffect(() => {
    mountedRef.current = true;
    const unsub = subscribeVoicesChanged(() => {
      setCaps(getSpeechCapabilities(languageRef.current));
    });
    return () => {
      mountedRef.current = false;
      unsub();
    };
  }, []);

  useEffect(() => {
    if (cloaked) {
      voiceSessionRef.current = false;
      setVoiceSessionActive(false);
      stopAllVoiceAudio();
      stopSpeechRecognition(recognitionRef.current, { abort: true });
      recognitionRef.current = null;
      setVoiceState("idle");
      setAudioLevel(0);
    }
  }, [cloaked]);

  useEffect(() => {
    let rafId = null;
    const tick = () => {
      const m = getAudioMetrics();
      setAudioLevel(m?.level || 0);
      if (voiceState === "listening" || voiceState === "speaking") {
        rafId = requestAnimationFrame(tick);
      } else {
        setAudioLevel(0);
      }
    };
    if (voiceState === "listening" || voiceState === "speaking") {
      rafId = requestAnimationFrame(tick);
    }
    return () => {
      if (rafId !== null) cancelAnimationFrame(rafId);
    };
  }, [voiceState]);

  const stopMic = useCallback(() => {
    stopSpeechRecognition(recognitionRef.current, { abort: true });
    recognitionRef.current = null;
  }, []);

  const interruptAudio = useCallback(() => {
    stopAllVoiceAudio();
    stopMic();
    setVoiceSessionActive(false);
    setVoiceState("idle");
    setSpeechStatus("Voice stopped.");
  }, [stopMic]);

  const toggleMute = useCallback(() => {
    setMuted((prev) => {
      const next = !prev;
      if (next) {
        stopSpeaking();
        stopMic();
        setSpeechStatus("Voice muted.");
      } else {
        setSpeechStatus("Voice unmuted.");
      }
      return next;
    });
  }, [stopMic]);

  const beginListening = useCallback(() => {
    if (cloaked || sending) return;
    stopSpeaking();
    stopMic();
    setVoiceSessionActive(true);
    setVoiceState("listening");
    setSpeechStatus(`Listening (${languageRef.current})...`);

    const handle = startSpeechRecognition({
      languageCode: languageRef.current,
      onTranscript: ({ finalText, interimText }) => {
        if (!mountedRef.current) return;
        const clean = (finalText || interimText || "").trim();
        if (!clean) return;
        if (isLikelySelfEcho(clean, lastSpokenRef.current.text, lastSpokenRef.current.endedAt)) {
          return;
        }
        setInput(clean);
        if (finalText) {
          stopMic();
          setVoiceState("thinking");
          submitRef.current?.(finalText);
        }
      },
      onError: (errMsg) => {
        if (!mountedRef.current) return;
        setVoiceState("idle");
        setSpeechStatus(errMsg || "Microphone paused.");
      },
      onEnd: () => {
        if (!mountedRef.current) return;
        if (!sending && voiceState === "listening") {
          setVoiceState("idle");
        }
      },
    });
    recognitionRef.current = handle;
  }, [cloaked, sending, stopMic, voiceState]);

  const speakReply = useCallback(
    async (text, langOverride = null, { haltAutoResume = false, consentOverride = null } = {}) => {
      const langCode = langOverride || languageRef.current;
      if (!text || mutedRef.current || cloaked) return;
      stopMic();
      try {
        await speakWithFallback({
          text,
          languageCode: langCode,
          sessionId,
          cloudConsentGranted: consentOverride !== null ? Boolean(consentOverride) : cloudConsentRef.current,
          synthesizeCloudTts: services?.ai?.available ? (payload) => api.synthesizeSpeech(payload) : null,
          onStart: () => {
            if (!mountedRef.current) return;
            setVoiceState("speaking");
            setSpeechStatus("Speaking...");
          },
          onEnd: () => {
            lastSpokenRef.current = { text, endedAt: Date.now() };
            if (!mountedRef.current) return;
            setVoiceState("idle");
            if (!haltAutoResume && voiceSessionRef.current && !cloaked && !mutedRef.current) {
              setTimeout(() => {
                if (mountedRef.current && voiceSessionRef.current) {
                  beginListening();
                }
              }, 350);
            }
          },
          onNeedsCloudVoiceConsent: (pendingInfo) => {
            if (!mountedRef.current) return;
            setPendingCloudVoiceReply(pendingInfo);
            setSpeechStatus("Consent needed for Gemini cloud speech output.");
          },
          onStatusNotice: (msg) => {
            if (mountedRef.current && msg) setSpeechStatus(msg);
          },
        });
      } catch (err) {
        if (mountedRef.current) {
          setVoiceState("idle");
          setSpeechStatus(err?.message || "Speech playback failed.");
        }
      }
    },
    [api, beginListening, cloaked, services?.ai?.available, sessionId, stopMic]
  );

  const executeStructuredActions = useCallback(
    (res) => {
      if (!res) return;

      const actions = Array.isArray(res.ui_actions)
        ? res.ui_actions.filter((a) => a && ALLOWED_WEBSITE_ACTIONS.has(a.action))
        : [];
      const failedAction = actions.find((a) => a.status === "failed");

      if (res.pending_confirmation) {
        setPendingConfirmation(res.pending_confirmation);
      } else if (
        [
          "appointment_simulated",
          "appointment_cancelled",
          "appointment_rescheduled",
          "appointment_booking_cancelled_draft",
          "appointment_cancel_aborted",
          "appointment_reschedule_aborted",
          "quick_cloak_activated",
        ].includes(res.intent)
      ) {
        setPendingConfirmation(null);
      }

      if (actions.length > 0 || res.navigation_target) {
        const latestAction = actions[actions.length - 1];
        setActionBanner({
          failed: Boolean(failedAction),
          action: latestAction?.action || "navigate_page",
          targetPage: res.navigation_target || latestAction?.target_page || null,
          message:
            failedAction?.message ||
            latestAction?.message ||
            (res.navigation_target ? `Opened ${res.navigation_target}` : ""),
        });
      }

      if (res.healthcare_data?.safebridge_plan_id) {
        onPlanSelected?.(res.healthcare_data.safebridge_plan_id);
      }

      setAgentCareState((prev) => {
        const next = { ...prev, refreshSeq: prev.refreshSeq + 1 };
        const hcData = res.healthcare_data;

        if (actions.some((a) => a.action === "discover_providers") && hcData?.providers) {
          next.providers = hcData.providers;
          next.providerFilters = hcData.filters_applied || null;
        }
        if (actions.some((a) => a.action === "list_appointments") && hcData?.appointments) {
          next.appointments = hcData.appointments;
        }
        if (
          (actions.some((a) =>
            ["confirm_appointment", "cancel_appointment", "reschedule_appointment"].includes(a.action)
          ) ||
            res.intent === "appointment_simulated") &&
          hcData?.appointment_id &&
          !failedAction
        ) {
          next.latestAppointment = hcData;
          if (Array.isArray(prev.appointments)) {
            const idx = prev.appointments.findIndex((a) => a.appointment_id === hcData.appointment_id);
            if (idx >= 0) {
              const updated = [...prev.appointments];
              updated[idx] = hcData;
              next.appointments = updated;
            } else {
              next.appointments = [hcData, ...prev.appointments];
            }
          } else {
            next.appointments = [hcData];
          }
        }
        if (actions.some((a) => a.action === "get_safebridge_plan") && hcData) {
          next.safebridgeBundle = hcData;
          if (hcData.plan?.plan_id) {
            onPlanSelected?.(hcData.plan.plan_id);
          }
        }
        if (
          (actions.some((a) => a.action === "prepare_clinical_handoff") ||
            res.intent === "clinical_handoff_preview" ||
            res.intent === "clinical_handoff_pdf") &&
          hcData
        ) {
          next.handoffDraft = hcData;
        }
        const resAct = actions.find((a) => a.action === "open_wellbeing_resource");
        if (resAct?.params?.topic) {
          next.resourceTopic = resAct.params.topic;
        }
        return next;
      });

      const target = res.navigation_target;
      if (target && ALLOWED_AGENT_PAGES.has(target)) {
        if (target === "cloak") {
          onActivateCloak?.(true);
          return;
        }
        onNavigate?.(target);
      } else if (actions.some((a) => a.action === "activate_quick_cloak")) {
        onActivateCloak?.(true);
      }
    },
    [onActivateCloak, onNavigate, onPlanSelected]
  );

  const submitMessage = useCallback(
    async (overrideText = null, extraContext = {}) => {
      const raw = (overrideText ?? input).trim();
      if (!raw || sending) return;

      stopSpeaking();
      if (overrideText === null) setInput("");
      setSending(true);
      setVoiceState("thinking");
      setSpeechStatus("Thinking...");

      onAppendMessage({
        role: "user",
        text: raw,
        language: languageRef.current,
        source: "voice_or_text",
      });

      try {
        const res = await api.sendAiMessage({
          sessionId,
          userText: raw,
          language: languageRef.current,
          context: {
            language: languageRef.current,
            ...extraContext,
          },
        });

        if (!mountedRef.current) return;

        const respLang = res.language || languageRef.current;
        if (respLang !== languageRef.current) {
          onSetLanguage?.(respLang);
        }
        const granted = Boolean(res.cloud_consent_granted);
        setCloudConsentGranted(granted);
        cloudConsentRef.current = granted;

        const replyText = res.reply_text || "";
        onAppendMessage({
          role: "assistant",
          text: replyText,
          spokenText: res.voice_text || replyText,
          language: respLang,
          intent: res.intent,
          riskLevel: res.risk_level,
          navigationTarget: res.navigation_target || null,
          uiActions: res.ui_actions || [],
          pendingConfirmation: res.pending_confirmation || null,
        });

        executeStructuredActions(res);

        if (res.risk_level === "crisis") {
          onOpenEscalation?.(
            [
              { name: "Tele-MANAS Helpline", phone: res.safebridge?.tele_manas_number || "14416" },
              { name: "Emergency Services", phone: res.safebridge?.emergency_number || "112" },
            ],
            res.reply_text
          );
          await speakReply(res.voice_text || replyText, respLang, { haltAutoResume: true, consentOverride: granted });
        } else {
          await speakReply(res.voice_text || replyText, respLang, { consentOverride: granted });
        }
      } catch (err) {
        if (!mountedRef.current) return;
        const errText = err?.message || "AURA service returned an error.";
        onAppendMessage({
          role: "assistant",
          text: `I could not complete that action because the backend returned an error: ${errText}. Nothing was fabricated or saved.`,
          language: languageRef.current,
          intent: "api_error",
        });
        setActionBanner({
          failed: true,
          action: "api_error",
          message: errText,
        });
        setVoiceState("idle");
        setSpeechStatus("Request failed.");
      } finally {
        if (mountedRef.current) {
          setSending(false);
        }
      }
    },
    [
      api,
      executeStructuredActions,
      input,
      onAppendMessage,
      onOpenEscalation,
      onSetLanguage,
      sending,
      sessionId,
      speakReply,
    ]
  );

  useEffect(() => {
    submitRef.current = submitMessage;
  }, [submitMessage]);

  const grantCloudConsent = useCallback(async () => {
    try {
      const res = await api.setCloudConsent({ sessionId, cloudAiConsent: true });
      const granted = Boolean(res.cloud_ai_consent);
      setCloudConsentGranted(granted);
      cloudConsentRef.current = granted;
      const replay = pendingCloudVoiceReply;
      setPendingCloudVoiceReply(null);
      if (replay?.text && granted) {
        await speakReply(replay.text, replay.languageCode || languageRef.current, { consentOverride: true });
      }
    } catch (err) {
      setSpeechStatus(err?.message || "Could not save consent.");
    }
  }, [api, pendingCloudVoiceReply, sessionId, speakReply]);

  return {
    messages,
    language,
    caps,
    input,
    setInput,
    sending,
    voiceState,
    voiceSessionActive,
    muted,
    audioLevel,
    speechStatus,
    cloudConsentGranted,
    pendingCloudVoiceReply,
    pendingConfirmation,
    actionBanner,
    agentCareState,
    executeStructuredActions,
    submitMessage,
    beginListening,
    interruptAudio,
    toggleMute,
    speakReply,
    grantCloudConsent,
  };
}
