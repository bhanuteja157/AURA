import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Mic, MicOff, Volume2, Loader2, ShieldAlert } from "lucide-react";
import VoiceOrbScene from "./VoiceOrbScene";
import { getAudioMetrics } from "../services/speechService";

const STATE_STYLES = {
  idle: {
    ring: "bg-[#E9F0EA] border-[#9BB6A1] text-[#1F4D36]",
    orbClass: "orb-idle",
    label: "Tap companion to speak",
  },
  listening: {
    ring: "bg-[#DCFCE7] border-[#1F4D36] text-[#1F4D36]",
    orbClass: "orb-listening",
    label: "Listening... (tap to stop)",
  },
  thinking: {
    ring: "bg-[#EDE9FE] border-[#7C3AED]/40 text-[#3730A3]",
    orbClass: "orb-thinking",
    label: "Thinking thoughtfully...",
  },
  speaking: {
    ring: "bg-[#D1FAE5] border-[#059669] text-[#065F46]",
    orbClass: "orb-speaking",
    label: "Speaking... (tap to interrupt)",
  },
  muted: {
    ring: "bg-[#F3F4F6] border-[#9CA3AF] text-[#4B5563]",
    orbClass: "orb-idle",
    label: "Microphone muted (tap to unmute)",
  },
  escalation: {
    ring: "bg-[#FFE4E6] border-[#E11D48] text-[#9F1239]",
    orbClass: "orb-listening",
    label: "Immediate support ready",
  },
  planning: {
    ring: "bg-[#E9F0EA] border-[#2A6F4E] text-[#1F4D36]",
    orbClass: "orb-thinking",
    label: "Planning safe steps...",
  },
  awaiting_approval: {
    ring: "bg-amber-50 border-amber-400 text-amber-900",
    orbClass: "orb-idle",
    label: "Waiting for your approval",
  },
  executing: {
    ring: "bg-[#D1FAE5] border-[#059669] text-[#065F46]",
    orbClass: "orb-speaking",
    label: "Executing approved steps...",
  },
  completed: {
    ring: "bg-[#E9F0EA] border-[#1F4D36] text-[#1F4D36]",
    orbClass: "orb-idle",
    label: "Verified complete",
  },
  failed: {
    ring: "bg-rose-50 border-rose-300 text-rose-900",
    orbClass: "orb-idle",
    label: "Action failed — tap to speak",
  },
  paused: {
    ring: "bg-slate-100 border-slate-300 text-slate-700",
    orbClass: "orb-idle",
    label: "Paused — tap to resume",
  },
  waiting_for_user: {
    ring: "bg-[#FFE4E6] border-[#E11D48] text-[#9F1239]",
    orbClass: "orb-listening",
    label: "Human support ready (14416)",
  },
};

const BAR_WEIGHTS = [0.4, 0.65, 0.9, 1.0, 0.9, 0.65, 0.4];

function AudioSpectrumBars({ active }) {
  const [levels, setLevels] = useState(() => BAR_WEIGHTS.map(() => 0.16));

  useEffect(() => {
    if (!active || typeof requestAnimationFrame !== "function") {
      setLevels(BAR_WEIGHTS.map(() => 0.16));
      return undefined;
    }

    let rafId = null;
    let tick = 0;
    const update = () => {
      tick += 0.14;
      const metrics = getAudioMetrics();
      const base = metrics.active ? Math.max(0.2, metrics.level) : 0.24;
      const bass = metrics.active ? metrics.bass : 0.2;
      const treble = metrics.active ? metrics.treble : 0.22;

      setLevels(
        BAR_WEIGHTS.map((weight, idx) => {
          const band = idx % 2 === 0 ? bass : treble;
          const ripple = 0.14 * Math.abs(Math.sin(tick + idx * 0.7));
          return Math.min(1, Math.max(0.16, (base * 0.7 + band * 0.45 + ripple) * weight));
        })
      );
      rafId = requestAnimationFrame(update);
    };
    rafId = requestAnimationFrame(update);
    return () => {
      if (rafId !== null && typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(rafId);
      }
    };
  }, [active]);

  return (
    <div className="flex h-5 items-center justify-center gap-1" aria-hidden="true" data-testid="audio-reactive-spectrum">
      {levels.map((val, idx) => (
        <span
          key={idx}
          style={{ transform: `scaleY(${val.toFixed(2)})` }}
          className={`h-4 w-1 origin-center rounded-full transition-transform duration-75 ${
            active ? "bg-[#1F4D36]" : "bg-[#CBD5CC]"
          }`}
        />
      ))}
    </div>
  );
}

export default function VoiceOrb({
  state = "idle",
  recognitionSupported = true,
  micMuted = false,
  voiceSessionActive = false,
  speechSourceLabel = "",
  backendStatusLabel = "",
  progressPercent = 0,
  onToggleListen,
  interimTranscript = "",
}) {
  const effectiveState = micMuted && state === "idle" ? "muted" : state;
  const style = STATE_STYLES[effectiveState] || STATE_STYLES.idle;

  const renderIcon = () => {
    if (effectiveState === "thinking" || effectiveState === "planning" || effectiveState === "executing") {
      return <Loader2 className="h-5 w-5 animate-spin" />;
    }
    if (effectiveState === "speaking") return <Volume2 className="h-5 w-5" />;
    if (effectiveState === "escalation" || effectiveState === "waiting_for_user") return <ShieldAlert className="h-5 w-5" />;
    if (micMuted || !recognitionSupported) return <MicOff className="h-5 w-5" />;
    return <Mic className="h-5 w-5" />;
  };

  const ariaLabel =
    effectiveState === "listening"
      ? "Stop voice input"
      : effectiveState === "speaking"
        ? "Interrupt AURA voice and speak"
        : "Start voice input";

  // Compact friendly SVG/CSS robot avatar fallback for non-WebGL / jsdom environments (~200px tall).
  const avatarFallback = (
    <div className="flex h-full w-full flex-col items-center justify-center">
      <div className="relative flex h-[165px] w-[140px] flex-col items-center justify-center rounded-3xl border border-[#DCE5DC] bg-[#FAF8F2] p-3 shadow-xs">
        <div className="flex h-11 w-16 items-center justify-center gap-3 rounded-2xl bg-[#1F2923]">
          <span className="h-2.5 w-2 rounded-full bg-[#D1FAE5]" />
          <span className="h-2.5 w-2 rounded-full bg-[#D1FAE5]" />
        </div>
        <div className="mt-2.5 flex h-16 w-16 items-center justify-center rounded-full border-2 border-[#1F4D36]/25 bg-white">
          <div className={`flex h-11 w-11 items-center justify-center rounded-full border ${style.ring} ${style.orbClass}`}>
            {renderIcon()}
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex flex-col items-center text-center select-none" data-orb-state={effectiveState}>
      {/* Compact ~190-210px 3D Companion Avatar with Integrated Chest Reactive Orb */}
      <motion.div
        whileHover={{ scale: 1.02 }}
        whileTap={{ scale: 0.98 }}
        className="relative h-[185px] w-[185px] sm:h-[210px] sm:w-[210px]"
      >
        <div className="h-full w-full">
          <VoiceOrbScene stateKey={effectiveState} fallback={avatarFallback} />
        </div>

        <button
          type="button"
          onClick={onToggleListen}
          aria-label={ariaLabel}
          className="absolute inset-0 cursor-pointer rounded-3xl bg-transparent focus:outline-none focus:ring-2 focus:ring-[#1F4D36] focus:ring-offset-2 focus:ring-offset-white"
        />
      </motion.div>

      <div className="mt-2 flex items-center gap-2">
        <AudioSpectrumBars active={effectiveState === "listening" || effectiveState === "speaking"} />
      </div>

      <button
        type="button"
        onClick={onToggleListen}
        className={`mt-2 inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition cursor-pointer ${style.ring}`}
      >
        {renderIcon()}
        <span>
          {backendStatusLabel && ["planning", "awaiting_approval", "executing", "paused", "completed", "failed"].includes(effectiveState)
            ? `${backendStatusLabel}${progressPercent > 0 && effectiveState === "executing" ? ` (${progressPercent}%)` : ""}`
            : style.label}
        </span>
      </button>

      {speechSourceLabel && effectiveState === "speaking" ? (
        <span className="mt-1.5 rounded-full bg-[#E9F0EA] px-2.5 py-0.5 text-[11px] font-medium text-[#1F4D36]">
          {speechSourceLabel}
        </span>
      ) : null}

      {voiceSessionActive && !micMuted && effectiveState !== "escalation" ? (
        <span className="mt-1 text-[11px] font-medium text-[#1F4D36]">
          Hands-free voice mode active (auto-resumes after reply)
        </span>
      ) : null}

      {interimTranscript ? (
        <p className="mt-1.5 max-w-xs text-xs italic text-[#525E57]">
          “{interimTranscript}”
        </p>
      ) : null}
    </div>
  );
}
