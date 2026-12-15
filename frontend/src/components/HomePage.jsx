import React from "react";
import {
  ArrowRight,
  Building2,
  HeartPulse,
  Globe,
  ShieldCheck,
  BookOpen,
  PhoneCall,
  IndianRupee,
  Lock,
  Clock,
  Layers,
  Compass,
  FileText,
  MessageCircleHeart,
} from "lucide-react";

const BARRIERS = [
  {
    icon: IndianRupee,
    title: "Cost & Affordability",
    desc: "Private therapy fees often keep care out of reach. AURA highlights free and nominal-fee public hospitals, medical colleges, and NGOs.",
  },
  {
    icon: Lock,
    title: "Social Stigma & Privacy",
    desc: "Many students hesitate to share personal struggles openly. AURA works anonymously without registration, keeping data on your device.",
  },
  {
    icon: Globe,
    title: "Language Barriers",
    desc: "Mental health tools rarely fit everyday speech. AURA supports English, हिन्दी, ಕನ್ನಡ, తెలుగు, and தமிழ் in voice and text.",
  },
  {
    icon: Clock,
    title: "Long Waiting Periods",
    desc: "Days or weeks between booking and a consultation can feel isolating. SafeBridge provides gentle, paced support while you wait.",
  },
  {
    icon: Layers,
    title: "Academic & Daily Overload",
    desc: "Anxiety often disrupts assignments, deadlines, and sleep. AURA breaks tasks into calm 15-minute steps with explicit permission.",
  },
  {
    icon: Compass,
    title: "Confusing Navigation",
    desc: "Knowing where to seek trustworthy help is hard. AURA helps prepare a clear, consented one-page handoff summary for clinicians.",
  },
];

const JOURNEY_STEPS = [
  {
    step: "01",
    title: "Express concerns",
    desc: "Speak naturally or type in your preferred language without creating an account.",
    targetTab: "talk",
  },
  {
    step: "02",
    title: "Understand barriers",
    desc: "Share cost, privacy, language, or workload concerns safely at your own pace.",
    targetTab: "talk",
  },
  {
    step: "03",
    title: "Find affordable care",
    desc: "Explore government hospitals, medical colleges, and NGOs in a clear directory.",
    targetTab: "care",
  },
  {
    step: "04",
    title: "Receive SafeBridge support",
    desc: "Follow gentle, non-judgmental check-ins and routines across clinic waiting periods.",
    targetTab: "safebridge",
  },
  {
    step: "05",
    title: "Prepare for consultation",
    desc: "Review, edit, and approve a concise one-page clinical handoff summary PDF.",
    targetTab: "handoff",
  },
];

export default function HomePage({ onNavigate, onOpenEscalation }) {
  return (
    <div className="space-y-16 pb-12">
      {/* Hero Section */}
      <section className="mx-auto max-w-6xl px-4 pt-6 sm:px-6 lg:pt-10">
        <div className="grid items-center gap-10 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#D4DFD5] bg-[#E9F0EA] px-3.5 py-1 text-xs font-semibold text-[#1F4D36]">
              <span>PS04 — The Inaccessible Mind</span>
            </div>

            <h1 className="text-4xl font-bold tracking-tight text-[#1F2923] sm:text-5xl">
              Mental healthcare, within your reach.
            </h1>

            <p className="text-base leading-relaxed text-[#4B5850] sm:text-lg">
              AURA (Adaptive Understanding &amp; Responsive Assistant) is an anonymous, voice-first
              mental wellbeing and care navigation companion built to bridge cost barriers, privacy
              fears, regional language gaps, long clinic waits, and everyday academic overwhelm.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                onClick={() => onNavigate("talk")}
                className="inline-flex items-center gap-2 rounded-xl bg-[#1F4D36] px-6 py-3 text-sm font-semibold text-white shadow-xs transition hover:bg-[#163827] cursor-pointer"
              >
                <MessageCircleHeart className="h-4 w-4" />
                Talk to AURA
              </button>

              <button
                type="button"
                onClick={() => onNavigate("care")}
                className="inline-flex items-center gap-2 rounded-xl border border-[#1F4D36]/30 bg-white px-6 py-3 text-sm font-semibold text-[#1F4D36] transition hover:border-[#1F4D36] hover:bg-[#F2F6F2] cursor-pointer"
              >
                <Building2 className="h-4 w-4" />
                Find Professional Care
              </button>
            </div>

            <div className="rounded-xl border border-[#E5E3D8] bg-white px-4 py-3 text-xs leading-relaxed text-[#525E57]">
              <strong className="text-[#1F2923]">Important clinical note:</strong> AURA supports
              emotional pacing, study organization, and care navigation. It{" "}
              <strong>does not</strong> diagnose conditions, prescribe medication, or replace licensed
              mental healthcare professionals.
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="overflow-hidden rounded-3xl border border-[#E5E3D8] bg-white shadow-sm">
              <img
                src="/images/hero-wellbeing.jpg"
                alt="Warm sunlit counseling armchair, linen throw, teacup, and indoor green plant in an ivory room"
                className="h-[320px] w-full object-cover sm:h-[380px]"
              />
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E5E3D8] bg-[#FAF8F2] px-5 py-3.5 text-xs">
                <div className="text-[#4B5850]">
                  Need immediate human counseling? Free 24/7 support via{" "}
                  <strong className="text-[#1F2923]">Tele-MANAS 14416</strong>.
                </div>
                <button
                  type="button"
                  onClick={() => onOpenEscalation([], "24/7 confidential human support is always available.")}
                  className="inline-flex items-center gap-1.5 font-semibold text-[#9F1239] hover:underline cursor-pointer"
                >
                  <PhoneCall className="h-3.5 w-3.5" /> Emergency Support
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Problem Statement Barriers */}
      <section className="mx-auto max-w-6xl px-4 sm:px-6">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold tracking-wider text-[#1F4D36] uppercase">
            Addressing PS04 Barriers
          </p>
          <h2 className="mt-1 text-2xl font-bold text-[#1F2923] sm:text-3xl">
            Designed around why people hesitate to seek support
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[#525E57]">
            Help fails when access requires accounts, fluent English, high private fees, or endless
            checklists while you are already exhausted.
          </p>
        </div>

        <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {BARRIERS.map((b) => {
            const Icon = b.icon;
            return (
              <div
                key={b.title}
                className="rounded-2xl border border-[#E5E3D8] bg-white p-6 shadow-2xs transition hover:border-[#A9C2AE]"
              >
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E9F0EA] text-[#1F4D36]">
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="mt-4 text-base font-semibold text-[#1F2923]">{b.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-[#525E57]">{b.desc}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* How AURA Supports Patients */}
      <section className="border-y border-[#E5E3D8] bg-[#FAF8F2] py-14">
        <div className="mx-auto max-w-6xl space-y-12 px-4 sm:px-6">
          <div className="grid items-center gap-8 lg:grid-cols-12">
            <div className="overflow-hidden rounded-3xl border border-[#E5E3D8] bg-white lg:col-span-5">
              <img
                src="/images/support-conversation.jpg"
                alt="Comfortable ivory and sage armchairs arranged calmly in a sunlit mental wellness counseling space"
                className="h-72 w-full object-cover"
              />
            </div>

            <div className="space-y-5 lg:col-span-7">
              <p className="text-xs font-semibold tracking-wider text-[#1F4D36] uppercase">
                How AURA Supports Patients
              </p>
              <h2 className="text-2xl font-bold text-[#1F2923] sm:text-3xl">
                Gentle support from first check-in to clinical consultation
              </h2>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="rounded-2xl border border-[#E5E3D8] bg-white p-4">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
                    <Building2 className="h-4 w-4 text-[#1F4D36]" />
                    Affordable Healthcare Discovery
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#525E57]">
                    Filter public clinics, medical colleges, and NGOs by budget and wait duration
                    (prototype simulated directory &amp; slots).
                  </p>
                </div>

                <div className="rounded-2xl border border-[#E5E3D8] bg-white p-4">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
                    <HeartPulse className="h-4 w-4 text-[#1F4D36]" />
                    SafeBridge Waiting Support
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#525E57]">
                    Adaptive conversational check-ins and faster care escalation if difficulties
                    worsen while awaiting an appointment.
                  </p>
                </div>

                <div className="rounded-2xl border border-[#E5E3D8] bg-white p-4">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
                    <Globe className="h-4 w-4 text-[#1F4D36]" />
                    Multilingual Conversations
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#525E57]">
                    Speak or type in English, हिन्दी, ಕನ್ನಡ, తెలుగు, or தமிழ் using local voices
                    or consent-gated Gemini TTS.
                  </p>
                </div>

                <div className="rounded-2xl border border-[#E5E3D8] bg-white p-4">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
                    <ShieldCheck className="h-4 w-4 text-[#1F4D36]" />
                    Anonymous Access &amp; Privacy
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#525E57]">
                    Zero mandatory login, local session storage, strict cloud consent gates, and
                    instant Quick Cloak (`Ctrl+Shift+H`).
                  </p>
                </div>
              </div>
            </div>
          </div>

          <div className="grid items-center gap-8 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <div className="inline-flex items-center gap-2 rounded-full bg-[#E9F0EA] px-3 py-1 text-xs font-semibold text-[#1F4D36]">
                <BookOpen className="h-3.5 w-3.5" />
                Practical Student &amp; Academic Relief
              </div>
              <h3 className="text-2xl font-bold text-[#1F2923]">
                Cognitive offloading &amp; calm workspace tools — always by permission
              </h3>
              <p className="text-sm leading-relaxed text-[#525E57]">
                Emotional distress makes everyday coursework feel immovable. With your explicit
                single-use approval token, AURA can read selected folders without altering original
                documents, break complex work into 15-minute chunks, recommend a 5-minute break, or
                help wind down late-night distractions cleanly.
              </p>
              <div className="flex flex-wrap gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => onNavigate("desktop")}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#1F4D36] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#163827] cursor-pointer"
                >
                  Open Desktop Companion <ArrowRight className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate("resources")}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#D4DFD5] bg-white px-4 py-2.5 text-xs font-semibold text-[#1F4D36] hover:bg-[#F2F6F2] cursor-pointer"
                >
                  Explore Wellbeing Resources
                </button>
              </div>
            </div>

            <div className="overflow-hidden rounded-3xl border border-[#E5E3D8] bg-white lg:col-span-5">
              <img
                src="/images/student-balance.jpg"
                alt="University student taking a calm tea break by a bright uncluttered wooden study desk near greenery"
                className="h-72 w-full object-cover"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Visual Patient Journey */}
      <section className="mx-auto max-w-6xl px-4 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold tracking-wider text-[#1F4D36] uppercase">
              Patient Journey
            </p>
            <h2 className="mt-1 text-2xl font-bold text-[#1F2923] sm:text-3xl">
              Clear, step-by-step guidance without clinical jargon
            </h2>
          </div>
          <span className="rounded-full border border-[#D4DFD5] bg-[#F2F6F2] px-3 py-1 text-xs font-medium text-[#525E57]">
            Appointment slots &amp; directory entries are prototype simulations
          </span>
        </div>

        <div className="mt-8 grid gap-4 md:grid-cols-5">
          {JOURNEY_STEPS.map((item, idx) => (
            <button
              key={item.step}
              type="button"
              onClick={() => onNavigate(item.targetTab)}
              className="group relative flex flex-col justify-between rounded-2xl border border-[#E5E3D8] bg-white p-5 text-left transition hover:border-[#1F4D36]/50 hover:shadow-xs cursor-pointer"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="rounded-full bg-[#E9F0EA] px-2.5 py-0.5 text-xs font-bold text-[#1F4D36]">
                    Step {item.step}
                  </span>
                  {idx < JOURNEY_STEPS.length - 1 ? (
                    <ArrowRight className="hidden h-4 w-4 text-[#8AA68F] md:block" />
                  ) : (
                    <FileText className="h-4 w-4 text-[#1F4D36]" />
                  )}
                </div>
                <h3 className="mt-3 text-sm font-semibold text-[#1F2923] group-hover:text-[#1F4D36]">
                  {item.title}
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#525E57]">{item.desc}</p>
              </div>
              <span className="mt-4 text-xs font-semibold text-[#1F4D36] group-hover:underline">
                Open stage →
              </span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
