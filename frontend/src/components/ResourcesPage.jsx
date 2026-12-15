import React, { useEffect, useState } from "react";
import {
  Wind,
  PhoneCall,
  BookOpen,
  Moon,
  HeartHandshake,
  Play,
  Pause,
  RotateCcw,
  ExternalLink,
  ShieldAlert,
} from "lucide-react";

const BREATH_PHASES = [
  { label: "Inhale softly", seconds: 4 },
  { label: "Hold gently", seconds: 4 },
  { label: "Exhale slowly", seconds: 6 },
];

const GROUNDING_STEPS = [
  "Notice 5 steady details you can see around the room (soft light, a wall corner, greenery).",
  "Feel 4 physical textures supporting you (your chair, the desk, your feet on the floor).",
  "Listen for 3 quiet background sounds without judging them.",
  "Identify 2 calm scents nearby (fresh air, warm tea, paper).",
  "Name 1 kind, realistic boundary you can honour for the next 15 minutes.",
];

export default function ResourcesPage({ onNavigate, onOpenEscalation, focusTopic = "general" }) {
  const [breathingActive, setBreathingActive] = useState(false);
  const [phaseIdx, setPhaseIdx] = useState(0);
  const [secLeft, setSecLeft] = useState(BREATH_PHASES[0].seconds);

  useEffect(() => {
    if (!breathingActive) return undefined;
    const id = setInterval(() => {
      setSecLeft((prev) => {
        if (prev > 1) return prev - 1;
        setPhaseIdx((cur) => {
          const next = (cur + 1) % BREATH_PHASES.length;
          setSecLeft(BREATH_PHASES[next].seconds);
          return next;
        });
        return 1;
      });
    }, 1000);
    return () => clearInterval(id);
  }, [breathingActive]);

  const currentPhase = BREATH_PHASES[phaseIdx];

  return (
    <div className="mx-auto max-w-6xl space-y-10 px-4 py-6 sm:px-6">
      {/* Header */}
      <div className="grid items-center gap-8 rounded-3xl border border-[#E5E3D8] bg-white p-6 sm:p-8 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-7">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#E9F0EA] px-3 py-1 text-xs font-semibold text-[#1F4D36]">
            <HeartHandshake className="h-3.5 w-3.5" />
            Practical Wellbeing Toolkit
          </span>
          <h1 className="text-3xl font-bold text-[#1F2923]">Mental Wellbeing Resources</h1>
          <p className="text-sm leading-relaxed text-[#525E57]">
            Evidence-informed grounding habits, sustainable study pacing, sleep wind-down practices,
            and verified public human support lines. These guides support self-care and do not replace
            individual clinical treatment.
          </p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => onNavigate("talk")}
              className="rounded-xl bg-[#1F4D36] px-4 py-2 text-xs font-semibold text-white hover:bg-[#163827] cursor-pointer"
            >
              Talk Through a Tool with AURA
            </button>
            <button
              type="button"
              onClick={() => onNavigate("care")}
              className="rounded-xl border border-[#D4DFD5] bg-[#FAF8F2] px-4 py-2 text-xs font-semibold text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
            >
              Browse Clinical Directory
            </button>
          </div>
        </div>
        <div className="overflow-hidden rounded-2xl border border-[#E5E3D8] lg:col-span-5">
          <img
            src="/images/student-balance.jpg"
            alt="Calm student environment with warm tea, closed notebook, and natural daylight"
            className="h-56 w-full object-cover"
          />
        </div>
      </div>

      {/* Interactive Paced Breathing & Grounding */}
      <div className="grid gap-6 md:grid-cols-2">
        <div className="flex flex-col justify-between rounded-2xl border border-[#E5E3D8] bg-white p-6">
          <div>
            <div className="flex items-center gap-2 text-base font-semibold text-[#1F2923]">
              <Wind className="h-5 w-5 text-[#1F4D36]" />
              Guided 4-4-6 Calming Breath
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-[#525E57]">
              Lengthening your exhale signals safety to your nervous system during exam spikes or
              anxious waiting periods.
            </p>
          </div>

          <div className="my-6 flex flex-col items-center justify-center rounded-2xl border border-[#E5E3D8] bg-[#FAF8F2] py-8">
            <div className="text-xs font-semibold tracking-wider text-[#1F4D36] uppercase">
              {currentPhase.label}
            </div>
            <div className="mt-2 font-mono text-4xl font-bold text-[#1F2923]">{secLeft}s</div>
            <p className="mt-1 text-[11px] text-[#525E57]">4s inhale • 4s hold • 6s exhale</p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setBreathingActive((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#1F4D36] px-4 py-2 text-xs font-semibold text-white hover:bg-[#163827] cursor-pointer"
            >
              {breathingActive ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {breathingActive ? "Pause Guide" : "Start Breathing Guide"}
            </button>
            <button
              type="button"
              onClick={() => {
                setBreathingActive(false);
                setPhaseIdx(0);
                setSecLeft(BREATH_PHASES[0].seconds);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#E5E3D8] px-3 py-2 text-xs font-medium text-[#525E57] hover:bg-[#FAF8F2] cursor-pointer"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </button>
          </div>
        </div>

        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-6">
          <div className="flex items-center gap-2 text-base font-semibold text-[#1F2923]">
            <BookOpen className="h-5 w-5 text-[#1F4D36]" />
            5-4-3-2-1 Sensory Grounding
          </div>
          <p className="mt-1.5 text-xs text-[#525E57]">
            Use whenever thoughts race or exam pressure feels overwhelming:
          </p>
          <ol className="mt-4 space-y-2.5 text-xs leading-relaxed text-[#37423B]">
            {GROUNDING_STEPS.map((line, i) => (
              <li key={i} className="flex gap-3 rounded-xl bg-[#FAF8F2] p-3">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#E9F0EA] text-[11px] font-bold text-[#1F4D36]">
                  {5 - i}
                </span>
                <span>{line}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>

      {/* Academic & Sleep Hygiene */}
      <div className="grid gap-6 md:grid-cols-2">
        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-6">
          <h2 className="flex items-center gap-2 text-base font-semibold text-[#1F2923]">
            <BookOpen className="h-4 w-4 text-[#1F4D36]" />
            15-Minute Academic Pacing Strategy
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-[#525E57]">
            Instead of attempting an entire syllabus or chapter at once, choose one concrete
            15-minute starting task (e.g., summarizing two pages or reading an assignment rubric),
            followed by a 5-minute away-from-screen pause. Use the Desktop Companion when you want
            permission-based help structuring folders or minimizing open tabs.
          </p>
        </div>

        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-6">
          <h2 className="flex items-center gap-2 text-base font-semibold text-[#1F2923]">
            <Moon className="h-4 w-4 text-[#1F4D36]" />
            Evening Screen Wind-Down Hygiene
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-[#525E57]">
            Dim display brightness 30–45 minutes before rest, close high-stimulation social tabs, and
            write down one single starting task for tomorrow morning so your mind does not have to
            rehearse it overnight.
          </p>
        </div>
      </div>

      {/* Verified National Helplines */}
      <div className="rounded-2xl border border-rose-200 bg-rose-50/60 p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-[#881337]">
              <ShieldAlert className="h-5 w-5" />
              Verified 24/7 Confidential Human Support (India)
            </h2>
            <p className="mt-1 text-xs text-[#4B5850]">
              If you ever feel unsafe or in crisis, please reach out directly to trained counselors:
            </p>
          </div>
          <button
            type="button"
            onClick={() => onOpenEscalation([], "Immediate confidential human support is always available.")}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#9F1239] px-4 py-2 text-xs font-semibold text-white hover:bg-[#881337] cursor-pointer"
          >
            <PhoneCall className="h-3.5 w-3.5" /> View Call Links
          </button>
        </div>

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-rose-200 bg-white p-4 text-xs">
            <div className="font-semibold text-[#1F2923]">Tele-MANAS (Government of India MoHFW)</div>
            <p className="mt-1 text-[#525E57]">24/7 toll-free counseling across 20+ Indian languages.</p>
            <div className="mt-2 flex flex-wrap items-center gap-3 font-semibold text-[#1F4D36]">
              <span>Call 14416 or 1800-891-4416</span>
              <a
                href="https://telemanas.mohfw.gov.in/"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 underline"
              >
                telemanas.mohfw.gov.in <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>

          <div className="rounded-xl border border-rose-200 bg-white p-4 text-xs">
            <div className="font-semibold text-[#1F2923]">National Emergency Response</div>
            <p className="mt-1 text-[#525E57]">Immediate physical safety or medical crisis assistance.</p>
            <div className="mt-2 flex flex-wrap items-center gap-3 font-semibold text-[#9F1239]">
              <span>Call 112 (or 108)</span>
              <a
                href="https://112.gov.in/"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 underline"
              >
                112.gov.in <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
