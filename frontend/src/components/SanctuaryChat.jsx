import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Send,
  Volume2,
  VolumeX,
  Plus,
  Trash2,
  MessageSquare,
  Moon,
  Coffee,
  Sparkles,
  AlertCircle,
  Globe,
  ShieldAlert,
} from "lucide-react";
import VoiceOrb from "./VoiceOrb";
import { SUPPORTED_LANGUAGES } from "../config/apiConfig";
import {
  getSpeechCapabilities,
  speakText,
  startSpeechRecognition,
  stopSpeaking,
} from "../services/speechService";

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
}) {
  const [inputText, setInputText] = useState("");
  const [interimText, setInterimText] = useState("");
  const [orbState, setOrbState] = useState("idle");
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [speechNotice, setSpeechNotice] = useState("");
  const [nextContext, setNextContext] = useState(null);
  const [breakBanner, setBreakBanner] = useState(null);
  const recognitionRef = useRef(null);
  const messagesEndRef = useRef(null);

  const speechCaps = useMemo(() => getSpeechCapabilities(), []);
  const currentLang = activeSession?.language || "en";
  const langCaps = speechCaps.voicesByLang[currentLang] || {};

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeSession?.messages?.length]);

  useEffect(() => {
    let cancelled = false;
    async function loadBridgeAndBreak() {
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
          if (!cancelled && (sess.break_recommended || sess.conversation_paused)) {
            setBreakBanner(sess);
          } else if (!cancelled) {
            setBreakBanner(null);
          }
        } catch {
          // optional desktop timer
        }
      }
    }
    loadBridgeAndBreak();
    return () => {
      cancelled = true;
    };
  }, [api, services?.healthcare?.available, services?.desktop?.available, activeSession?.sessionId]);

  const handleToggleListen = () => {
    if (orbState === "listening") {
      recognitionRef.current?.stop();
      setOrbState("idle");
      return;
    }
    stopSpeaking();
    setSpeechNotice("");
    setInterimText("");
    setOrbState("listening");
    const rec = startSpeechRecognition({
      languageCode: currentLang,
      onTranscript: ({ finalText, interimText: interim }) => {
        setInterimText(interim);
        if (finalText) {
          setInputText((prev) => (prev ? `${prev} ${finalText}` : finalText));
          setInterimText("");
        }
      },
      onError: (msg) => {
        setSpeechNotice(msg);
        setOrbState("idle");
      },
      onEnd: () => {
        setOrbState((prev) => (prev === "listening" ? "idle" : prev));
      },
    });
    if (!rec) {
      setOrbState("idle");
    } else {
      recognitionRef.current = rec;
    }
  };

  const speakIfEnabled = (text) => {
    if (!autoSpeak || !text) return;
    speakText(text, currentLang, {
      onStart: () => setOrbState("speaking"),
      onEnd: () => setOrbState("idle"),
    });
  };

  const handleSend = async (e) => {
    e?.preventDefault();
    const trimmed = inputText.trim();
    if (!trimmed) return;
    setInputText("");
    setInterimText("");
    setSpeechNotice("");
    onAppendMessage({ role: "user", text: trimmed, language: currentLang, source: "user" });
    setOrbState("thinking");

    // 1. Run SafeBridge multi-factor safety assessment when Healthcare backend is online
    let triage = null;
    if (services?.healthcare?.available) {
      try {
        triage = await api.assessSafeBridge({
          sessionId: activeSession.sessionId,
          text: trimmed,
          riskScore: 0.0,
          language: currentLang,
        });
        if (triage.escalate) {
          setOrbState("escalation");
          onAppendMessage({
            role: "assistant",
            text: triage.guidance,
            language: currentLang,
            source: "safebridge_triage",
            escalation: triage,
          });
          onOpenEscalation(triage.helpline_resources, triage.guidance);
          speakIfEnabled(triage.guidance);
          return;
        }
      } catch {
        // continue to AI engine check below
      }
    }

    // 2. Call Manish's AI Engine (8002 or /api/ai) — never fabricate responses when offline
    if (services?.ai?.available) {
      try {
        const aiRes = await api.sendAiMessage({
          sessionId: activeSession.sessionId,
          userText: trimmed,
          language: currentLang,
          context: {
            safebridge_next: nextContext?.next_activity || null,
            triage_severity: triage?.severity || null,
          },
        });
        const reply = aiRes.reply_text || JSON.stringify(aiRes);
        onAppendMessage({
          role: "assistant",
          text: reply,
          language: aiRes.language || currentLang,
          source: "ai_engine",
          meta: { intent: aiRes.intent, risk_level: aiRes.risk_level },
        });
        speakIfEnabled(reply);
        return;
      } catch (err) {
        onAppendMessage({
          role: "system",
          text: `AI Engine request error: ${err.message}`,
          language: currentLang,
          source: "service_error",
        });
        setOrbState("idle");
        return;
      }
    }

    // AI Engine offline: report honestly without fabricating AI conversation
    const offlineNotice = triage
      ? `SafeBridge check recorded (severity: ${triage.severity}). ${triage.guidance} Note: AI Engine (port 8002) is currently offline, so live AI conversational generation is unavailable.`
      : "AI Engine (port 8002) is currently offline. Live SafeBridge triage, care discovery, check-ins, and handoff tools remain available in the tabs above.";
    onAppendMessage({
      role: "system",
      text: offlineNotice,
      language: currentLang,
      source: "offline_notice",
    });
    setOrbState("idle");
  };

  return (
    <div className="grid gap-5 lg:grid-cols-12">
      {/* Left Sidebar: Anonymous Sessions & Language */}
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

          <div className="mt-3 max-h-48 space-y-1.5 overflow-y-auto pr-1">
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

        {/* Language Selection */}
        <div className="rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-teal-100">
            <Globe className="h-4 w-4 text-teal-300" />
            Voice & Text Language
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
            {speechCaps.recognitionSupported ? "Speech input ready" : "Text input fallback"} •{" "}
            {speechCaps.synthesisSupported
              ? langCaps.ttsVoiceAvailable
                ? `TTS voice (${langCaps.voiceName})`
                : "TTS fallback voice (browser-dependent)"
              : "TTS unsupported in this browser"}
          </p>
        </div>

        {/* SafeBridge Next Cue & Bedtime / Break Guidance */}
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

      {/* Main Sanctuary Voice + Chat Canvas */}
      <section className="flex flex-col rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-4 sm:p-6 lg:col-span-8">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-3">
          <div>
            <h2 className="text-base font-semibold text-white">AURA Sanctuary</h2>
            <p className="text-xs text-slate-400">
              Session ID: <span className="font-mono text-teal-300">{activeSession?.sessionId}</span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                if (autoSpeak) stopSpeaking();
                setAutoSpeak((v) => !v);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/70 px-3 py-1.5 text-xs text-slate-200 hover:border-teal-400/50"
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

        {breakBanner ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-100">
            <span className="inline-flex items-center gap-2">
              <Coffee className="h-4 w-4 text-amber-300" />
              {breakBanner.voice_prompt || "You have been focusing for a while — consider a gentle 5-minute break."}
            </span>
            <button
              type="button"
              onClick={() => onNavigateTab("desktop")}
              className="rounded-lg bg-amber-400/20 px-2.5 py-1 font-medium text-amber-100 hover:bg-amber-400/30"
            >
              Manage Break
            </button>
          </div>
        ) : null}

        <VoiceOrb
          state={orbState}
          recognitionSupported={speechCaps.recognitionSupported}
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
        <div className="flex-1 space-y-3 overflow-y-auto rounded-xl border border-slate-800/80 bg-[#060d18]/70 p-4 min-h-[240px] max-h-[340px]">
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
                  {!isUser && !isSystem ? (
                    <div className="mt-1.5 flex items-center gap-2 text-[10px] text-slate-400">
                      <button
                        type="button"
                        onClick={() => speakIfEnabled(msg.text)}
                        className="inline-flex items-center gap-1 text-teal-300 hover:underline"
                      >
                        <Volume2 className="h-3 w-3" /> Listen
                      </button>
                      <span>• {msg.source || "aura"}</span>
                    </div>
                  ) : null}
                </div>
              </div>
            );
          })}
          <div ref={messagesEndRef} />
        </div>

        {/* Input Form */}
        <form onSubmit={handleSend} className="mt-3 flex gap-2">
          <input
            type="text"
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            placeholder="Share what feels heavy, ask for care options, or speak using the orb..."
            className="flex-1 rounded-xl border border-slate-700 bg-slate-900/90 px-4 py-3 text-sm text-white placeholder-slate-400 focus:border-teal-400 focus:outline-none"
          />
          <button
            type="submit"
            disabled={!inputText.trim() || orbState === "thinking"}
            className="inline-flex items-center gap-1.5 rounded-xl bg-teal-500 px-4 py-3 text-sm font-semibold text-slate-950 transition hover:bg-teal-400 disabled:opacity-45"
          >
            <Send className="h-4 w-4" />
            Send
          </button>
        </form>
      </section>
    </div>
  );
}
