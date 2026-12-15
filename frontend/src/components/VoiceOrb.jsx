import React from "react";
import { Mic, MicOff, Volume2, Loader2, ShieldAlert } from "lucide-react";

const STATE_STYLES = {
  idle: {
    ring: "from-teal-400/25 via-cyan-500/15 to-slate-900/40 border-teal-400/35",
    core: "from-teal-300/85 via-cyan-400/65 to-sky-700/85",
    halo: "border-teal-400/25",
    anim: "orb-idle",
    label: "Tap orb to speak",
    showHalo: false,
  },
  listening: {
    ring: "from-sky-400/50 via-teal-400/35 to-indigo-900/40 border-sky-300/70",
    core: "from-sky-300 via-teal-300 to-cyan-500",
    halo: "border-sky-300/45",
    anim: "orb-listening",
    label: "Listening... (tap to stop)",
    showHalo: true,
  },
  thinking: {
    ring: "from-indigo-400/35 via-teal-400/30 to-slate-900/45 border-indigo-300/55",
    core: "from-teal-300/90 via-indigo-300/80 to-cyan-600/90",
    halo: "border-indigo-300/35",
    anim: "orb-thinking",
    label: "Thinking calmly...",
    showHalo: true,
  },
  speaking: {
    ring: "from-emerald-400/45 via-teal-400/35 to-cyan-900/40 border-emerald-300/65",
    core: "from-emerald-300 via-teal-300 to-cyan-500",
    halo: "border-emerald-300/45",
    anim: "orb-speaking",
    label: "Speaking... (tap to interrupt)",
    showHalo: true,
  },
  muted: {
    ring: "from-slate-600/35 via-slate-700/25 to-slate-900/60 border-slate-500/45",
    core: "from-slate-400/75 via-slate-500/65 to-slate-700/85",
    halo: "border-slate-500/20",
    anim: "orb-idle",
    label: "Microphone muted (tap to unmute & speak)",
    showHalo: false,
  },
  escalation: {
    ring: "from-rose-400/45 via-amber-400/25 to-slate-900/50 border-rose-400/70",
    core: "from-rose-300/90 via-amber-300/70 to-rose-700/80",
    halo: "border-rose-400/40",
    anim: "orb-listening",
    label: "Human support ready",
    showHalo: true,
  },
};

export default function VoiceOrb({
  state = "idle",
  recognitionSupported = true,
  micMuted = false,
  voiceSessionActive = false,
  speechSourceLabel = "",
  onToggleListen,
  interimTranscript = "",
}) {
  const effectiveState = micMuted && state === "idle" ? "muted" : state;
  const style = STATE_STYLES[effectiveState] || STATE_STYLES.idle;

  const renderIcon = () => {
    if (effectiveState === "thinking") return <Loader2 className="h-10 w-10 animate-spin text-slate-950" />;
    if (effectiveState === "speaking") return <Volume2 className="h-10 w-10 text-slate-950" />;
    if (effectiveState === "escalation") return <ShieldAlert className="h-10 w-10 text-slate-950" />;
    if (micMuted || !recognitionSupported) return <MicOff className="h-9 w-9 text-slate-950/85" />;
    return <Mic className="h-10 w-10 text-slate-950" />;
  };

  const ariaLabel =
    effectiveState === "listening"
      ? "Stop voice input"
      : effectiveState === "speaking"
        ? "Interrupt AURA voice and speak"
        : "Start voice input";

  return (
    <div className="flex flex-col items-center justify-center py-5 select-none">
      <div className="relative flex h-56 w-56 items-center justify-center">
        {/* Ambient outer atmosphere halo */}
        <span
          aria-hidden="true"
          className={`pointer-events-none absolute inset-1 rounded-full bg-gradient-to-tr from-teal-400/10 via-sky-400/5 to-transparent blur-2xl`}
        />

        {/* Dynamic expanding ripple rings for listening / thinking / speaking */}
        {style.showHalo ? (
          <>
            <span
              aria-hidden="true"
              className={`pointer-events-none absolute inset-4 rounded-full border ${style.halo} orb-halo-pulse`}
            />
            <span
              aria-hidden="true"
              style={{ animationDelay: "0.9s" }}
              className={`pointer-events-none absolute inset-4 rounded-full border ${style.halo} orb-halo-pulse`}
            />
          </>
        ) : null}

        <button
          type="button"
          onClick={onToggleListen}
          aria-label={ariaLabel}
          className={`relative flex h-44 w-44 items-center justify-center rounded-full border bg-gradient-to-br transition-all duration-500 focus:outline-none focus:ring-2 focus:ring-teal-400/70 focus:ring-offset-4 focus:ring-offset-[#060d18] ${style.ring} ${style.anim} cursor-pointer`}
        >
          <span className="pointer-events-none absolute inset-3.5 rounded-full border border-white/15 bg-slate-950/20 backdrop-blur-sm" />
          <span
            className={`relative flex h-28 w-28 items-center justify-center rounded-full bg-gradient-to-br shadow-inner transition-transform duration-300 ${style.core}`}
          >
            {renderIcon()}
          </span>
        </button>
      </div>

      <p className="mt-1 text-xs font-semibold tracking-[0.16em] text-teal-200/90 uppercase">
        {style.label}
      </p>

      {speechSourceLabel && effectiveState === "speaking" ? (
        <span className="mt-1.5 rounded-full border border-emerald-400/25 bg-emerald-500/10 px-3 py-0.5 text-[11px] font-medium text-emerald-200">
          {speechSourceLabel}
        </span>
      ) : null}

      {voiceSessionActive && !micMuted && effectiveState !== "escalation" ? (
        <span className="mt-1.5 rounded-full border border-sky-400/25 bg-sky-500/10 px-3 py-0.5 text-[10px] font-medium text-sky-200/90">
          Hands-free voice session active (auto-resumes after AURA speaks)
        </span>
      ) : null}

      {interimTranscript ? (
        <p className="mt-2 max-w-md text-center text-sm italic text-sky-200/95">
          “{interimTranscript}”
        </p>
      ) : null}
    </div>
  );
}
