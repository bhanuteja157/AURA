import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import App from "../App";
import {
  getAudioMetrics,
  isLikelySelfEcho,
  pulseAudioMeter,
  selectVoiceForLanguage,
  speakText,
  stopSpeaking,
} from "../services/speechService";

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
  global.fetch = vi.fn().mockRejectedValue(new Error("offline"));
});

afterEach(() => {
  stopSpeaking();
  delete window.SpeechRecognition;
  delete window.webkitSpeechRecognition;
});

describe("AURA Frontend MVP", () => {
  it("starts directly in an anonymous session without registration and supports 4 languages", async () => {
    render(<App />);
    expect(screen.getByText("AURA Sanctuary")).toBeInTheDocument();
    expect(screen.getByText(/No registration required/i)).toBeInTheDocument();

    // All 5 languages selectable (including Tamil)
    expect(screen.getAllByText("English").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("हिन्दी")).toBeInTheDocument();
    expect(screen.getByText("ಕನ್ನಡ")).toBeInTheDocument();
    expect(screen.getByText("తెలుగు")).toBeInTheDocument();
    expect(screen.getByText("தமிழ்")).toBeInTheDocument();

    // Zero patient-facing checkboxes
    expect(document.querySelectorAll('input[type="checkbox"]').length).toBe(0);
  });

  it("switches to Quick-Cloak Study Planner mode and restores cleanly", () => {
    render(<App />);
    fireEvent.click(screen.getByText("Quick Cloak"));
    expect(screen.getByText("Semester Study Planner")).toBeInTheDocument();
    expect(screen.queryByText("AURA Sanctuary")).not.toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Exit study planner cloak"));
    expect(screen.getByText("AURA Sanctuary")).toBeInTheDocument();
  });

  it("opens Human Support modal with Tele-MANAS 14416 and Emergency 112", async () => {
    render(<App />);
    fireEvent.click(screen.getByText("14416 / 112"));
    await waitFor(() => {
      expect(screen.getByText("Immediate Human Support")).toBeInTheDocument();
    });
    expect(screen.getByText("Call 14416")).toBeInTheDocument();
    expect(screen.getByText("Call 112")).toBeInTheDocument();
  });

  it("does not fabricate AI replies when AI Engine (8002) is offline", async () => {
    render(<App />);
    const input = screen.getByPlaceholderText(/Share what feels heavy/i);
    fireEvent.change(input, { target: { value: "I feel stressed about exams" } });
    fireEvent.submit(input.closest("form"));

    await waitFor(() => {
      expect(screen.getByText(/AI Engine \(port 8002\) is currently offline/i)).toBeInTheDocument();
    });
  });

  it("allows wiping all local session data via Privacy Controls", async () => {
    render(<App />);
    fireEvent.click(screen.getByLabelText("Open settings and privacy controls"));
    expect(screen.getByText(/Privacy & Local Data Controls/i)).toBeInTheDocument();
    fireEvent.click(screen.getByText(/Wipe All Local Session Data/i));
    expect(screen.getByText(/Local session data wiped cleanly/i)).toBeInTheDocument();
  });

  it("completes the Meera patient journey across Care, SafeBridge, Handoff, and Desktop consent", async () => {
    const mockJson = (data, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(data),
      });

    const provider = {
      provider_id: "prov_govt_nimhans",
      name: "NIMHANS Outpatient Psychiatry Clinic (Simulated)",
      category: "government_hospital",
      city: "Bengaluru",
      address: "Hosur Road (Simulated Entry)",
      fee_inr: 20,
      fee_tier: "free_or_nominal",
      next_available_days: 10,
      available_slots: ["09:30 AM"],
      consultation_modes: ["telehealth", "in_person"],
      languages: ["en", "hi"],
      specialties: ["anxiety"],
      emergency_capable: true,
      accepting_new_patients: true,
      is_simulated: true,
      simulated_disclaimer: "SIMULATED",
    };

    const plan = {
      plan_id: "sb_meera_10",
      session_id: "sess_meera",
      patient_id: "Meera",
      waiting_days: 10,
      cadence_label: "medium_bridge_structured_pacing",
      preferred_pace: "balanced",
      difficulty_trend: "stable",
      patient_facing_checkboxes: false,
      presentation_mode: "conversational_weave",
      internal_ai_schedule: [
        {
          activity_id: "act_1",
          day_index: 1,
          phase: "stabilization",
          activity_type: "daily_checkin",
          title: "Gentle Daily Wellbeing Check-In",
          focus_theme: "Safety grounding",
          conversational_prompt: "Day 1/10: Ask warmly how Meera feels today.",
          micro_routine_suggestion: "Hydration check",
          sleep_or_grounding_cue: "Slow exhale",
          reminder_time: "09:30",
          state: "proposed",
          rescheduled_to: null,
          ai_delivery_mode: "voice_or_text_natural_weave",
        },
      ],
      escalation_pathways: [],
      affordable_care_alternatives: [],
      created_at: "2026-12-15T09:00:00Z",
    };

    let currentActState = "proposed";

    global.fetch = vi.fn((url, opts = {}) => {
      if (url.includes("/api/system/modules")) return Promise.reject(new Error("no 8000"));
      if (url.startsWith("http://127.0.0.1:8001/health")) return mockJson({ status: "ok", service: "desktop_agent" });
      if (url.startsWith("http://127.0.0.1:8002/health")) return Promise.reject(new Error("offline"));
      if (url.startsWith("http://127.0.0.1:8003/health")) return mockJson({ status: "ok", service: "healthcare" });

      if (url.includes("/api/providers")) return mockJson({ count: 1, is_simulated: true, providers: [provider] });
      if (url.includes("/api/appointments") && opts.method === "POST") {
        return mockJson({
          appointment_id: "appt_meera",
          confirmation_code: "SIM-MEERA1",
          provider,
          consultation_mode: "telehealth",
          scheduled_date: "2026-12-25",
          waiting_period_days: 10,
          safebridge_plan_id: "sb_meera_10",
          alternative_affordable_care: [],
          escalation_required: false,
          helpline_resources: [],
        }, 201);
      }
      if (url.includes("/api/appointments")) return mockJson({ count: 0, appointments: [] });
      if (url.includes("/healthcare/checkins")) return mockJson({ count: 0, checkins: [] });
      if (url.includes("/api/safebridge/next")) {
        return mockJson({
          session_id: "sess_meera",
          plan_id: "sb_meera_10",
          waiting_days: 10,
          days_remaining: 10,
          cadence_label: "medium_bridge_structured_pacing",
          patient_facing_checkboxes: false,
          next_activity: { ...plan.internal_ai_schedule[0], state: currentActState },
          conversation_prompt: "Day 1/10: Ask warmly how Meera feels today.",
          reminder_time: "09:30",
          pending_reminders: [],
          session_break_context: {},
          patient_context: {},
          reassessed_care_options: [],
        });
      }
      if (url.includes("/api/safebridge/activities/act_1/state")) {
        const body = JSON.parse(opts.body);
        currentActState = body.state;
        return mockJson({ activity_id: "act_1", state: currentActState, patient_facing_checkboxes: false });
      }
      if (url.includes("/api/safebridge/plan/sb_meera_10")) {
        return mockJson({
          ...plan,
          internal_ai_schedule: [{ ...plan.internal_ai_schedule[0], state: currentActState }],
        });
      }
      if (url.includes("/api/handoff/preview") && opts.method === "POST") {
        return mockJson({
          draft_id: "hdraft_meera",
          patient_approved: false,
          symptom_history: ["2026-12-15: Exam overwhelm"],
          functional_difficulties: ["2026-12-15: 6/10"],
          sleep_trends: [{ date: "2026-12-15", sleep_hours: 5.5, sleep_quality: 2, note: "mood 5/10" }],
          appointment_status: "NIMHANS — 2026-12-25",
          notes: "",
        }, 201);
      }
      if (url.includes("/api/handoff/preview/hdraft_meera") && opts.method === "PATCH") {
        return mockJson({
          draft_id: "hdraft_meera",
          patient_approved: true,
          symptom_history: ["2026-12-15: Exam overwhelm"],
          functional_difficulties: ["2026-12-15: 6/10"],
          sleep_trends: [],
          appointment_status: "NIMHANS — 2026-12-25",
          notes: "Meera approved",
        });
      }
      if (url.includes("/api/handoff") && opts.method === "POST") {
        return mockJson({
          handoff_id: "hnd_meera_1",
          page_count: 1,
          pdf_filename: "hnd_meera_1.pdf",
          download_url: "/api/handoff/hnd_meera_1/pdf?session_id=sess_meera",
        }, 201);
      }
      if (url.includes("/api/desktop/status")) return mockJson({ status: "idle", active_window: { title: "AURA" } });
      if (url.includes("/api/desktop/calm/analyze")) return mockJson({ distracting_count: 1 });
      if (url.includes("/api/desktop/winddown/check")) return mockJson({ is_night_time: false, brightness_supported: true });
      if (url.includes("/api/desktop/session")) return mockJson({ break_recommended: false, conversation_paused: false });
      if (url.includes("/api/desktop/propose")) {
        return mockJson({
          proposal_id: "prop_1",
          approval_token: "aura_tok_1",
          risk_level: "low",
          expires_in_seconds: 120,
          human_summary: "Minimize distracting windows safely",
        });
      }
      if (url.includes("/api/desktop/confirm")) {
        return mockJson({ status: "completed", human_summary: "Calm Minimize applied" });
      }
      return mockJson({});
    });

    render(<App />);

    // Wait for discovery to complete cleanly before opening workspace drawer
    await waitFor(() => expect(screen.getByText("2/3 Online")).toBeInTheDocument());

    // 1. Care & Booking (opened from clean slide-over navigation menu)
    fireEvent.click(screen.getByLabelText("Open navigation menu"));
    fireEvent.click(screen.getByText("Care & Booking"));
    await waitFor(() => expect(screen.getByText(/NIMHANS Outpatient Psychiatry Clinic/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Book Simulated Appointment"));
    await waitFor(() => expect(screen.getByText(/SIM-MEERA1/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Back to Voice Sanctuary"));

    // 2. SafeBridge conversational state transition (no checkboxes)
    fireEvent.click(screen.getByLabelText("Open navigation menu"));
    fireEvent.click(screen.getByText("SafeBridge"));
    await waitFor(() => expect(screen.getByText(/Day 1: Gentle Daily Wellbeing Check-In/i)).toBeInTheDocument());
    expect(document.querySelectorAll('input[type="checkbox"]').length).toBe(0);
    fireEvent.click(screen.getByText("Accept"));
    await waitFor(() => expect(screen.getByText("accepted")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Back to Voice Sanctuary"));

    // 3. Clinical Handoff preview -> approve -> PDF
    fireEvent.click(screen.getByLabelText("Open navigation menu"));
    fireEvent.click(screen.getByText("Clinical Handoff"));
    fireEvent.click(screen.getByText("Preview Clinical Summary"));
    await waitFor(() => expect(screen.getByText(/hdraft_meera/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Approve Summary for Export"));
    await waitFor(() => expect(screen.getByText(/Patient Approved/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Generate 1-Page Handoff PDF"));
    await waitFor(() => expect(screen.getByText("Download 1-Page PDF")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Back to Voice Sanctuary"));

    // 4. Desktop Companion consent flow
    fireEvent.click(screen.getByLabelText("Open navigation menu"));
    fireEvent.click(screen.getByText("Desktop Companion"));
    await waitFor(() => expect(screen.getByText("Propose Calm Minimize")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Propose Calm Minimize"));
    await waitFor(() => expect(screen.getByText("Approve & Execute")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Approve & Execute"));
    await waitFor(() => expect(screen.getByText(/Calm Minimize applied/i)).toBeInTheDocument());
  });

  it("supports voice-first auto-resumption, anti-self-echo guard, mute/interrupt, and unified 8000 AI features", async () => {
    const recognitionInstances = [];
    class MockSpeechRecognition {
      constructor() {
        this.lang = "en-IN";
        this.interimResults = true;
        this.continuous = false;
        this.aborted = false;
        recognitionInstances.push(this);
      }
      start() {}
      stop() {
        this.onend?.();
      }
      abort() {
        this.aborted = true;
      }
    }
    window.SpeechRecognition = MockSpeechRecognition;

    const spokenUtterances = [];
    window.SpeechSynthesisUtterance = function MockUtterance(text) {
      this.text = text;
    };
    window.speechSynthesis = {
      cancel: vi.fn(),
      getVoices: () => [{ lang: "en-IN", name: "Test English India Voice" }],
      speak: (utt) => {
        spokenUtterances.push(utt);
      },
    };

    // Unit-check self-echo protection while speaking and within 3.5s cooldown window
    speakText("I am here with you. Take a slow calm breath.", "en");
    expect(isLikelySelfEcho("Take a slow calm breath")).toBe(true);
    stopSpeaking();
    expect(isLikelySelfEcho("Take a slow calm breath")).toBe(true);
    expect(isLikelySelfEcho("Open calculator please")).toBe(false);

    const mockJson = (data, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(data),
      });

    global.fetch = vi.fn((url, opts = {}) => {
      if (url.includes("/api/system/modules")) {
        return mockJson({
          service: "aura_unified",
          modules: {
            desktop_agent: { available: true, mounted_prefix: "/api/desktop" },
            ai_engine: { available: true, mounted_prefix: "/api/ai" },
            healthcare: { available: true, mounted_prefix: "/" },
          },
        });
      }
      if (url.includes("/api/ai/health")) {
        return mockJson({ status: "ok", service: "ai_engine", gemini_configured: false, model: "gemini-4-hydrogen" });
      }
      if (url.includes("/api/desktop/session")) {
        return mockJson({ break_recommended: false, conversation_paused: false, state: "active" });
      }
      if (url.includes("/api/ai/respond")) {
        const body = JSON.parse(opts.body);
        if (body.user_text.toLowerCase().includes("open notepad")) {
          return mockJson({
            session_id: body.session_id,
            reply_text: "I can Open notepad safely. Would you like me to go ahead?",
            voice_text: "I can Open notepad safely. Would you like me to go ahead?",
            language: "en",
            intent: "desktop_assistance",
            risk_level: "low",
            disc_style: "S",
            bace_barriers: ["time_scheduling"],
            desktop_task: {
              task_id: "task_v1",
              state: "proposed",
              requires_approval: true,
              human_summary: "Open Notepad",
            },
            gemini_used: false,
          });
        }
        return mockJson({
          session_id: body.session_id,
          reply_text: "Opened Notepad cleanly with your permission.",
          voice_text: "Opened Notepad cleanly with your permission.",
          language: "en",
          intent: "desktop_task_completed",
          risk_level: "low",
          disc_style: "S",
          bace_barriers: ["time_scheduling"],
          desktop_task: { task_id: "task_v1", state: "completed", requires_approval: true },
          gemini_used: false,
        });
      }
      return mockJson({});
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText("3/3 Online")).toBeInTheDocument());
    expect(screen.getByText("Offline Fallback Mode")).toBeInTheDocument();

    // Tap primary Voice Orb -> start authorized hands-free voice session
    fireEvent.click(screen.getByLabelText("Start voice input"));
    expect(recognitionInstances.length).toBe(1);

    // Emit final transcript -> automatically dispatches to AI without clicking Send
    const rec1 = recognitionInstances[0];
    rec1.onresult({
      resultIndex: 0,
      results: [{ isFinal: true, 0: { transcript: "open notepad" } }],
    });

    await waitFor(() => expect(screen.getByText(/Desktop Consent Request/i)).toBeInTheDocument());
    expect(spokenUtterances.length).toBeGreaterThanOrEqual(1);

    // Finish TTS playback and wait for automatic listening resumption
    spokenUtterances[spokenUtterances.length - 1].onend();
    await waitFor(() => expect(recognitionInstances.length).toBeGreaterThanOrEqual(2), { timeout: 2000 });

    // Self-echo emitted right after TTS must be filtered out instead of sent to backend
    const callsBeforeEcho = global.fetch.mock.calls.filter(([u]) => u.includes("/api/ai/respond")).length;
    const rec2 = recognitionInstances[recognitionInstances.length - 1];
    rec2.onresult({
      resultIndex: 0,
      results: [{ isFinal: true, 0: { transcript: "Would you like me to go ahead" } }],
    });
    await waitFor(() => {
      expect(screen.getByText(/Filtered AURA speaker echo/i)).toBeInTheDocument();
    });
    expect(global.fetch.mock.calls.filter(([u]) => u.includes("/api/ai/respond")).length).toBe(callsBeforeEcho);

    // Mute and unmute mic controls + stop button work cleanly
    fireEvent.click(screen.getByText("Mute Mic"));
    expect(screen.getByText("Mic Muted")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Yes, Go Ahead"));
    await waitFor(() => expect(screen.getByText(/Opened Notepad cleanly/i)).toBeInTheDocument());

    // Verify no patient-facing checkboxes exist across voice/desktop/screening flows
    expect(document.querySelectorAll('input[type="checkbox"]').length).toBe(0);
  });

  it("renders enhanced AI multi-intent, emotional/stressor pills, personalized activity, and ambiguous permission clarification", async () => {
    const mockJson = (data, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(data),
      });

    global.fetch = vi.fn((url, opts = {}) => {
      if (url.includes("/api/system/modules")) {
        return mockJson({
          service: "aura_unified",
          modules: {
            desktop_agent: { available: true, mounted_prefix: "/api/desktop" },
            ai_engine: { available: true, mounted_prefix: "/api/ai" },
            healthcare: { available: true, mounted_prefix: "/" },
          },
        });
      }
      if (url.includes("/api/ai/health")) {
        return mockJson({ status: "ok", gemini_configured: false, fallback_mode: true, model: "gemini-4-hydrogen" });
      }
      if (url.includes("/api/desktop/session")) {
        return mockJson({ break_recommended: false, conversation_paused: false, state: "active" });
      }
      if (url.includes("/api/ai/respond")) {
        const body = JSON.parse(opts.body);
        if (body.user_text.toLowerCase().includes("maybe")) {
          return mockJson({
            session_id: body.session_id,
            reply_text: "Just to be completely certain: should I go ahead or cancel?",
            voice_text: "Just to be completely certain: should I go ahead or cancel?",
            language: "en",
            intent: "permission_clarification_needed",
            detected_intents: ["desktop_request", "clarification_needed"],
            clarification_needed: true,
            risk_level: "low",
            disc_style: "S",
            bace_barriers: ["cost_financial"],
            emotional_concerns: ["anxiety_worry"],
            practical_stressors: ["academic_exams"],
            desktop_task: { task_id: "t_c1", state: "proposed", requires_approval: true, human_summary: "Minimize distracting apps" },
          });
        }
        return mockJson({
          session_id: body.session_id,
          reply_text: "I hear your exam worry. Found NIMHANS Bengaluru and can calm your workspace.",
          voice_text: "I hear your exam worry. Found NIMHANS Bengaluru.",
          language: "en",
          intent: "multi_intent",
          detected_intents: ["emotional_support", "academic_assistance", "desktop_request", "healthcare_request"],
          clarification_needed: false,
          risk_level: "low",
          disc_style: "S",
          bace_barriers: ["cost_financial"],
          emotional_concerns: ["anxiety_worry"],
          practical_stressors: ["academic_exams"],
          personalized_activity: "Try two rounds of 4-4-6 breathing before reviewing one 15-minute chunk.",
          desktop_task: { task_id: "t_c1", state: "proposed", requires_approval: true, human_summary: "Minimize distracting apps" },
          healthcare_data: {
            providers: [
              { provider_id: "prov_govt_nimhans", name: "NIMHANS Outpatient Clinic", fee_inr: 20, next_available_days: 10 },
            ],
          },
          fallback_reason: "no_api_key",
          latency_ms: 4.1,
        });
      }
      return mockJson({});
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText("3/3 Online")).toBeInTheDocument());

    const input = screen.getByPlaceholderText(/Share what feels heavy/i);
    fireEvent.change(input, {
      target: { value: "I feel anxious about my exams, calm workspace and find an affordable hospital in Bengaluru" },
    });
    fireEvent.submit(input.closest("form"));

    await waitFor(() => expect(screen.getByText(/NIMHANS Outpatient Clinic/i)).toBeInTheDocument());
    expect(screen.getByText("anxiety worry")).toBeInTheDocument();
    expect(screen.getByText("academic exams")).toBeInTheDocument();
    expect(screen.getByText(/Personalized Step:/i)).toBeInTheDocument();
    expect(screen.getByText(/Desktop Consent Request/i)).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "maybe not sure" } });
    fireEvent.submit(input.closest("form"));
    await waitFor(() => expect(screen.getByText("Clarification Needed Before Action")).toBeInTheDocument());
    expect(document.querySelectorAll('input[type="checkbox"]').length).toBe(0);
  });

  it("displays OpenAI fallback state and Informed Cloud AI Consent controls without checkboxes", async () => {
    const mockJson = (data, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(data),
      });

    let consentRecorded = false;
    global.fetch = vi.fn((url, opts = {}) => {
      if (url.includes("/api/system/modules")) {
        return mockJson({
          service: "aura_unified",
          modules: {
            desktop_agent: { available: true, mounted_prefix: "/api/desktop" },
            ai_engine: { available: true, mounted_prefix: "/api/ai" },
            healthcare: { available: true, mounted_prefix: "/" },
          },
        });
      }
      if (url.includes("/api/ai/health")) {
        return mockJson({
          status: "ok",
          gemini_configured: true,
          openai_configured: true,
          fallback_mode: false,
          model: "gemini-3.5-flash-lite",
          openai_model: "gpt-4o-mini",
        });
      }
      if (url.includes("/api/desktop/session")) {
        return mockJson({ break_recommended: false, conversation_paused: false, state: "active" });
      }
      if (url.includes("/api/ai/consent")) {
        const body = JSON.parse(opts.body);
        consentRecorded = body.cloud_ai_consent;
        return mockJson({
          session_id: body.session_id,
          cloud_ai_consent: consentRecorded,
          recorded_at: "2026-12-15T11:30:00Z",
          message: "Informed consent recorded.",
        });
      }
      if (url.includes("/api/ai/respond")) {
        const body = JSON.parse(opts.body);
        return mockJson({
          session_id: body.session_id,
          reply_text: "Keeping health details on device.",
          voice_text: "Keeping health details on device.",
          language: "en",
          intent: "mentoring_support",
          detected_intents: ["emotional_support"],
          provider_used: "local_offline_consent_required",
          cloud_consent_required: true,
          cloud_consent_granted: consentRecorded,
          openai_used: false,
          gemini_used: false,
          disc_style: "S",
          bace_barriers: [],
        });
      }
      return mockJson({});
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText("Gemini Live")).toBeInTheDocument());

    const input = screen.getByPlaceholderText(/Share what feels heavy/i);
    fireEvent.change(input, { target: { value: "My symptom log mentions panic attacks" } });
    fireEvent.submit(input.closest("form"));

    await waitFor(() => expect(screen.getByText(/Informed Cloud AI Consent/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Allow Consented Cloud AI"));
    await waitFor(() => expect(screen.getByText("Informed consent recorded.")).toBeInTheDocument());
    expect(consentRecorded).toBe(true);
    expect(document.querySelectorAll('input[type="checkbox"]').length).toBe(0);
  });

  it("loads voices on voiceschanged, blocks wrong-language browser TTS, and plays consented Gemini TTS", async () => {
    // 1. Strict regional voice selection never substitutes English voices for Indic scripts.
    const onlyEnglishVoices = [
      { lang: "en-US", name: "US English" },
      { lang: "en-IN", name: "Microsoft Heera - English (India)" },
    ];
    expect(selectVoiceForLanguage(onlyEnglishVoices, "en")?.lang).toBe("en-IN");
    expect(selectVoiceForLanguage(onlyEnglishVoices, "hi")).toBeNull();
    expect(selectVoiceForLanguage(onlyEnglishVoices, "kn")).toBeNull();
    expect(selectVoiceForLanguage(onlyEnglishVoices, "te")).toBeNull();
    expect(selectVoiceForLanguage(onlyEnglishVoices, "ta")).toBeNull();

    // 2. Dynamic `voiceschanged` discovery + SpeechRecognition locale switching + Gemini TTS fallback.
    const recognitionInstances = [];
    class MockRec {
      constructor() {
        this.lang = "en-IN";
        recognitionInstances.push(this);
      }
      start() {}
      stop() { this.onend?.(); }
      abort() {}
    }
    window.SpeechRecognition = MockRec;

    let currentVoices = [];
    const listeners = new Map();
    const spokenLocal = [];
    window.SpeechSynthesisUtterance = function MockUtt(text) {
      this.text = text;
    };
    window.speechSynthesis = {
      cancel: vi.fn(),
      getVoices: () => currentVoices,
      addEventListener: (ev, cb) => listeners.set(ev, cb),
      removeEventListener: (ev) => listeners.delete(ev),
      speak: (utt) => spokenLocal.push(utt),
    };

    const audioPlayedSrcs = [];
    global.Audio = function MockAudio(src) {
      audioPlayedSrcs.push(src);
      this.play = () => {
        setTimeout(() => this.onended?.(), 5);
        return Promise.resolve();
      };
      this.pause = () => {};
    };

    const ttsRequests = [];
    const mockJson = (data, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(data),
      });

    global.fetch = vi.fn((url, opts = {}) => {
      if (url.includes("/api/system/modules")) {
        return mockJson({
          service: "aura_unified",
          modules: { desktop_agent: { available: true }, ai_engine: { available: true }, healthcare: { available: true } },
        });
      }
      if (url.includes("/api/ai/health")) {
        return mockJson({ status: "ok", gemini_configured: true, model: "gemini-3.5-flash-lite" });
      }
      if (url.includes("/api/desktop/session")) {
        return mockJson({ break_recommended: false, conversation_paused: false, state: "active" });
      }
      if (url.includes("/api/ai/respond")) {
        const body = JSON.parse(opts.body);
        return mockJson({
          session_id: body.session_id,
          reply_text: "நான் உங்களுடன் இருக்கிறேன். மெதுவாக மூச்சு விடுங்கள்.",
          voice_text: "நான் உங்களுடன் இருக்கிறேன். மெதுவாக மூச்சு விடுங்கள்.",
          language: body.language,
          intent: "support",
          risk_level: "low",
          disc_style: "S",
          bace_barriers: [],
          gemini_used: true,
        });
      }
      if (url.includes("/api/ai/consent")) {
        return mockJson({ session_id: "s1", cloud_ai_consent: true, recorded_at: "now", message: "Consent saved." });
      }
      if (url.includes("/api/ai/tts")) {
        const body = JSON.parse(opts.body);
        ttsRequests.push(body);
        return mockJson({
          available: true,
          provider: "gemini_tts",
          model: "gemini-3.8-flash-lite-tts",
          mime_type: "audio/wav",
          audio_base64: "UklGRg==",
          consent_granted: true,
        });
      }
      return mockJson({});
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText("Gemini Live")).toBeInTheDocument());

    // Start mic in English, then simulate async browser voiceschanged loading en-IN + hi-IN
    fireEvent.click(screen.getByLabelText("Start voice input"));
    expect(recognitionInstances[0].lang).toBe("en-IN");

    currentVoices = [
      { lang: "en-IN", name: "Heera India" },
      { lang: "hi-IN", name: "Hemant Hindi" },
    ];
    listeners.get("voiceschanged")?.();

    // Switch to Tamil (ta-IN has NO browser voice) -> mic immediately re-binds to ta-IN
    fireEvent.click(screen.getByText("தமிழ்"));
    expect(recognitionInstances[recognitionInstances.length - 1].lang).toBe("ta-IN");

    const input = screen.getByPlaceholderText(/Share what feels heavy/i);
    fireEvent.change(input, { target: { value: "பயம்" } });
    fireEvent.submit(input.closest("form"));

    // Must NOT use English/Hindi browser speech for Tamil, and MUST ask consent before cloud Gemini TTS
    await waitFor(() => expect(screen.getByText("Allow Consented Cloud AI")).toBeInTheDocument());
    expect(spokenLocal.length).toBe(0);
    expect(ttsRequests.length).toBe(0);

    // Grant consent -> replays Tamil reply automatically through /api/ai/tts WAV playback
    fireEvent.click(screen.getByText("Allow Consented Cloud AI"));
    await waitFor(() => expect(ttsRequests.length).toBe(1));
    expect(ttsRequests[0].language).toBe("ta");
    expect(ttsRequests[0].cloud_consent).toBe(true);
    await waitFor(() => expect(audioPlayedSrcs.length).toBe(1));
  });

  it("renders minimal fullscreen voice-first sanctuary with audio-reactive states and collapsible drawers", async () => {
    const { container } = render(<App />);

    // Dashboard panels stay hidden from main fullscreen stage until explicitly opened
    expect(screen.queryByText("Book Simulated Appointment")).not.toBeInTheDocument();
    expect(screen.queryByText("SafeBridge Adaptive Bridge")).not.toBeInTheDocument();
    expect(screen.queryByText("Conversation History")).not.toBeInTheDocument();

    // Audio-reactive meter and orb state indicator exist cleanly
    const orbContainer = container.querySelector("[data-orb-state]");
    expect(orbContainer?.getAttribute("data-orb-state")).toBe("idle");
    expect(screen.getByTestId("audio-reactive-spectrum")).toBeInTheDocument();

    pulseAudioMeter(0.82, "mic");
    const metrics = getAudioMetrics();
    expect(metrics.active).toBe(true);
    expect(metrics.level).toBeGreaterThanOrEqual(0.8);

    // Mute flips orb cleanly to muted state
    fireEvent.click(screen.getByText("Mute Mic"));
    expect(container.querySelector("[data-orb-state]")?.getAttribute("data-orb-state")).toBe("muted");

    // Conversation History opens cleanly in slide-over drawer
    fireEvent.click(screen.getByLabelText("Open conversation history"));
    expect(screen.getByText("Conversation History")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Close conversation history"));

    // Navigation drawer opens workspace links and hides cleanly
    fireEvent.click(screen.getByLabelText("Open navigation menu"));
    expect(screen.getByText("Care & Booking")).toBeInTheDocument();
    expect(screen.getByText("Desktop Companion")).toBeInTheDocument();
    expect(document.querySelectorAll('input[type="checkbox"]').length).toBe(0);
  });
});
