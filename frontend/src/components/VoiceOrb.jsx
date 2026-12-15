import React, { useEffect, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Mic, MicOff, Volume2, Loader2, ShieldAlert } from "lucide-react";
import VoiceOrbScene from "./VoiceOrbScene";
import { getAudioMetrics } from "../services/speechService";

const STATE_STYLES = {
  idle: {
    ring: "from-teal-400/20 via-cyan-500/15 to-slate-900/40 border-teal-400/35",
    core: "from-teal-300/80 via-cyan-400/60 to-sky-700/80",
    glow: "bg-teal-400/15",
    anim: "orb-idle",
    label: "Tap orb to speak",
  },
  listening: {
    ring: "from-sky-400/45 via-teal-400/30 to-indigo-900/40 border-sky-300/65",
    core: "from-sky-300 via-teal-300 to-cyan-500",
    glow: "bg-sky-400/25",
    anim: "orb-listening",
    label: "Listening... (tap to stop)",
  },
  thinking: {
    ring: "from-indigo-400/35 via-teal-400/25 to-slate-900/45 border-indigo-300/55",
    core: "from-teal-300/90 via-indigo-300/80 to-cyan-600/90",
    glow: "bg-indigo-400/25",
    anim: "orb-thinking",
    label: "Thinking calmly...",
  },
  speaking: {
    ring: "from-emerald-400/40 via-teal-400/30 to-cyan-900/40 border-emerald-300/60",
    core: "from-emerald-300 via-teal-300 to-cyan-500",
    glow: "bg-emerald-400/25",
    anim: "orb-speaking",
    label: "Speaking... (tap to interrupt)",
  },
  muted: {
    ring: "from-slate-600/30 via-slate-700/20 to-slate-900/60 border-slate-500/40",
    core: "from-slate-400/70 via-slate-500/60 to-slate-700/80",
    glow: "bg-slate-500/10",
    anim: "orb-idle",
    label: "Microphone muted (tap to unmute & speak)",
  },
  escalation: {
    ring: "from-rose-400/40 via-amber-400/25 to-slate-900/50 border-rose-400/65",
    core: "from-rose-300/90 via-amber-300/70 to-rose-700/80",
    glow: "bg-rose-400/20",
    anim: "orb-listening",
    label: "Human support ready",
  },
};

const BAR_WEIGHTS = [0.35, 0.55, 0.78, 0.96, 1.0, 0.88, 1.0, 0.96, 0.78, 0.55, 0.35];

function AudioSpectrumBars({ active }) {
  const [levels, setLevels] = useState(() => BAR_WEIGHTS.map(() => 0.14));

  useEffect(() => {
    if (!active || typeof requestAnimationFrame !== "function") {
      setLevels(BAR_WEIGHTS.map(() => 0.14));
      return undefined;
    }

    let rafId = null;
    let tick = 0;
    const update = () => {
      tick += 0.14;
      const metrics = getAudioMetrics();
      const base = metrics.active ? Math.max(0.18, metrics.level) : 0.22;
      const bass = metrics.active ? metrics.bass : 0.18;
      const treble = metrics.active ? metrics.treble : 0.2;

      setLevels(
        BAR_WEIGHTS.map((weight, idx) => {
          const bandMod = idx % 2 === 0 ? bass : treble;
          const harmonic = 0.12 * Math.abs(Math.sin(tick + idx * 0.65));
          return Math.min(1, Math.max(0.14, (base * 0.7 + bandMod * 0.45 + harmonic) * weight));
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
    <div
      className="flex h-7 items-center justify-center gap-1"
      aria-hidden="true"
      data-testid="audio-reactive-spectrum"
    >
      {levels.map((val, idx) => (
        <span
          key={idx}
          style={{ transform: `scaleY(${val.toFixed(2)})` }}
          className={`h-6 w-1 origin-center rounded-full transition-transform duration-75 ${
            active ? "bg-gradient-to-t from-teal-400 via-cyan-300 to-emerald-300" : "bg-white/15"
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
  onToggleListen,
  interimTranscript = "",
}) {
  const effectiveState = micMuted && state === "idle" ? "muted" : state;
  const style = STATE_STYLES[effectiveState] || STATE_STYLES.idle;

  const renderIcon = () => {
    if (effectiveState === "thinking") return <Loader2 className="h-7 w-7 animate-spin text-teal-100/90" />;
    if (effectiveState === "speaking") return <Volume2 className="h-7 w-7 text-emerald-100/95" />;
    if (effectiveState === "escalation") return <ShieldAlert className="h-7 w-7 text-rose-100/95" />;
    if (micMuted || !recognitionSupported) return <MicOff className="h-7 w-7 text-slate-200/80" />;
    return <Mic className="h-7 w-7 text-teal-100/95" />;
  };

  const ariaLabel =
    effectiveState === "listening"
      ? "Stop voice input"
      : effectiveState === "speaking"
        ? "Interrupt AURA voice and speak"
        : "Start voice input";

  // Renders cleanly in WebGL-capable browsers via R3F, and gracefully in headless/jsdom via CSS/SVG orb.
  const orbFallback = (
    <div className="flex h-full w-full items-center justify-center">
      <div
        className={`relative flex h-44 w-44 items-center justify-center rounded-full border bg-gradient-to-br transition-all duration-500 ${style.ring} ${style.anim}`}
      >
        <span className="pointer-events-none absolute inset-3 rounded-full border border-white/15 bg-slate-950/25 backdrop-blur-sm" />
        <span className={`relative flex h-24 w-24 items-center justify-center rounded-full bg-gradient-to-br ${style.core}`}>
          {renderIcon()}
        </span>
      </div>
    </div>
  );

  return (
    <div className="flex flex-col items-center justify-center select-none" data-orb-state={effectiveState}>
      <motion.div
        whileHover={{ scale: 1.025 }}
        whileTap={{ scale: 0.97 }}
        transition={{ type: "spring", stiffness: 260, damping: 22 }}
        className="relative flex h-64 w-64 items-center justify-center sm:h-80 sm:w-80"
      >
        {/* Ambient cosmic backlight glow reacting smoothly to orb state */}
        <motion.div
          aria-hidden="true"
          animate={{
            scale: effectiveState === "listening" || effectiveState === "speaking" ? [1, 1.1, 1] : [0.96, 1.03, 0.96],
            opacity: effectiveState === "muted" ? 0.25 : 0.75,
          }}
          transition={{ duration: effectiveState === "idle" ? 5 : 2, repeat: Infinity, ease: "easeInOut" }}
          className={`pointer-events-none absolute inset-6 rounded-full blur-3xl transition-colors duration-700 ${style.glow}`}
        />

        {/* Interactive Three.js / R3F Audio-Reactive 3D Orb & Particles */}
        <div className="pointer-events-none absolute inset-0">
          <VoiceOrbScene stateKey={effectiveState} fallback={orbFallback} />
        </div>

        {/* Centered Invisible/Subtle Accessible Trigger Surface over the 3D Orb */}
        <button
          type="button"
          onClick={onToggleListen}
          aria-label={ariaLabel}
          className="relative z-10 flex h-44 w-44 cursor-pointer items-center justify-center rounded-full bg-slate-950/15 backdrop-blur-[1px] transition hover:bg-slate-950/5 focus:outline-none focus:ring-2 focus:ring-teal-300/60 focus:ring-offset-4 focus:ring-offset-[#030712]"
        >
          <span className="flex h-14 w-14 items-center justify-center rounded-full border border-white/15 bg-slate-950/40 shadow-lg backdrop-blur-md">
            {renderIcon()}
          </span>
        </button>
      </motion.div>

      {/* Audio-Reactive Visualization Strip */}
      <AudioSpectrumBars active={effectiveState === "listening" || effectiveState === "speaking"} />

      <AnimatePresence mode="wait">
        <motion.p
          key={style.label}
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.2 }}
          className="mt-1.5 text-xs font-semibold tracking-[0.18em] text-teal-200/90 uppercase"
        >
          {style.label}
        </motion.p>
      </AnimatePresence>

      <AnimatePresence>
        {speechSourceLabel && effectiveState === "speaking" ? (
          <motion.span
            key="speech-source"
            initial={{ opacity: 0, scale: 0.94 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.94 }}
            className="mt-1.5 rounded-full border border-emerald-400/25 bg-emerald-500/10 px-3 py-0.5 text-[11px] font-medium text-emerald-200"
          >
            {speechSourceLabel}
          </motion.span>
        ) : null}
      </AnimatePresence>

      {voiceSessionActive && !micMuted && effectiveState !== "escalation" ? (
        <span className="mt-1.5 rounded-full border border-sky-400/25 bg-sky-500/10 px-3 py-0.5 text-[10px] font-medium text-sky-200/90">
          Hands-free voice session active (auto-resumes after AURA speaks)
        </span>
      ) : null}

      <AnimatePresence>
        {interimTranscript ? (
          <motion.p
            key="interim"
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="mt-2 max-w-md text-center text-sm italic text-sky-200/95"
          >
            “{interimTranscript}”
          </motion.p>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
