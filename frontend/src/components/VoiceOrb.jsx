import React from "react";
import { Mic, MicOff, Volume2, Loader2, ShieldAlert } from "lucide-react";

const STATE_STYLES = {
  idle: {
    ring: "from-teal-400/30 via-cyan-500/20 to-slate-900/40 border-teal-400/40",
    core: "from-teal-300/80 via-cyan-400/60 to-sky-700/80",
    anim: "orb-idle",
    label: "Tap orb to speak",
  },
  listening: {
    ring: "from-sky-400/50 via-teal-400/35 to-indigo-900/40 border-sky-300/70",
    core: "from-sky-300 via-teal-300 to-cyan-500",
    anim: "orb-listening",
    label: "Listening... (tap to stop)",
  },
  thinking: {
    ring: "from-teal-500/35 via-indigo-500/25 to-slate-900/50 border-teal-300/50",
    core: "from-teal-400/80 via-indigo-400/60 to-slate-800",
    anim: "orb-idle",
    label: "Thinking calmly...",
  },
  speaking: {
    ring: "from-emerald-400/45 via-teal-400/35 to-cyan-900/40 border-emerald-300/60",
    core: "from-emerald-300 via-teal-300 to-cyan-500",
    anim: "orb-speaking",
    label: "Speaking... (tap to interrupt)",
  },
  muted: {
    ring: "from-slate-600/35 via-slate-700/25 to-slate-900/60 border-slate-500/50",
    core: "from-slate-400/70 via-slate-500/60 to-slate-700/80",
    anim: "orb-idle",
    label: "Microphone muted (tap to unmute & speak)",
  },
  escalation: {
    ring: "from-rose-400/45 via-amber-400/25 to-slate-900/50 border-rose-400/70",
    core: "from-rose-300/90 via-amber-300/70 to-rose-700/80",
    anim: "orb-listening",
    label: "Human support ready",
  },
};

export default function VoiceOrb({
  state = "idle",
  recognitionSupported = true,
  micMuted = false,
  voiceSessionActive = false,
  onToggleListen,
  interimTranscript = "",
}) {
  const effectiveState = micMuted && state === "idle" ? "muted" : state;
  const style = STATE_STYLES[effectiveState] || STATE_STYLES.idle;

  const renderIcon = () => {
    if (effectiveState === "thinking") return <Loader2 className="h-9 w-9 animate-spin text-slate-950" />;
    if (effectiveState === "speaking") return <Volume2 className="h-9 w-9 text-slate-950" />;
    if (effectiveState === "escalation") return <ShieldAlert className="h-9 w-9 text-slate-950" />;
    if (micMuted || !recognitionSupported) return <MicOff className="h-8 w-8 text-slate-950/85" />;
    return <Mic className="h-9 w-9 text-slate-950" />;
  };

  const ariaLabel =
    effectiveState === "listening"
      ? "Stop voice input"
      : effectiveState === "speaking"
        ? "Interrupt AURA voice and speak"
        : "Start voice input";

  return (
    <div className="flex flex-col items-center justify-center py-3 select-none">
      <button
        type="button"
        onClick={onToggleListen}
        aria-label={ariaLabel}
        className={`relative flex h-40 w-40 items-center justify-center rounded-full border bg-gradient-to-br transition-all duration-500 focus:outline-none focus:ring-2 focus:ring-teal-400/70 focus:ring-offset-4 focus:ring-offset-[#060d18] ${style.ring} ${style.anim} cursor-pointer`}
      >
        <span className="absolute inset-3 rounded-full border border-white/15 bg-slate-950/20 backdrop-blur-sm" />
        <span
          className={`relative flex h-24 w-24 items-center justify-center rounded-full bg-gradient-to-br shadow-inner transition-transform duration-300 ${style.core}`}
        >
          {renderIcon()}
        </span>
      </button>
      <p className="mt-3 text-xs font-semibold tracking-wide text-teal-200/90 uppercase">
        {style.label}
      </p>
      {voiceSessionActive && !micMuted && effectiveState !== "escalation" ? (
        <span className="mt-1 rounded-full border border-sky-400/30 bg-sky-500/10 px-2.5 py-0.5 text-[10px] font-medium text-sky-200">
          Hands-free voice session active (auto-resumes after AURA speaks)
        </span>
      ) : null}
      {interimTranscript ? (
        <p className="mt-1.5 max-w-md text-center text-xs italic text-sky-200/90">
          “{interimTranscript}”
        </p>
      ) : null}
    </div>
  );
}
