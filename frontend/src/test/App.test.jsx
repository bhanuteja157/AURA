import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import App from "../App";

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
  global.fetch = vi.fn().mockRejectedValue(new Error("offline"));
});

describe("AURA Frontend MVP", () => {
  it("starts directly in an anonymous session without registration and supports 4 languages", async () => {
    render(<App />);
    expect(screen.getByText("AURA Sanctuary")).toBeInTheDocument();
    expect(screen.getByText(/No registration required/i)).toBeInTheDocument();

    // All 4 languages selectable
    expect(screen.getAllByText("English").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("हिन्दी")).toBeInTheDocument();
    expect(screen.getByText("ಕನ್ನಡ")).toBeInTheDocument();
    expect(screen.getByText("తెలుగు")).toBeInTheDocument();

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

    // Wait for Care & Booking tab after discovery
    await waitFor(() => expect(screen.getByText("2/3 Online")).toBeInTheDocument());

    // 1. Care & Booking
    fireEvent.click(screen.getByText("Care & Booking"));
    await waitFor(() => expect(screen.getByText(/NIMHANS Outpatient Psychiatry Clinic/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Book Simulated Appointment"));
    await waitFor(() => expect(screen.getByText(/SIM-MEERA1/i)).toBeInTheDocument());

    // 2. SafeBridge conversational state transition (no checkboxes)
    fireEvent.click(screen.getByText("SafeBridge"));
    await waitFor(() => expect(screen.getByText(/Day 1: Gentle Daily Wellbeing Check-In/i)).toBeInTheDocument());
    expect(document.querySelectorAll('input[type="checkbox"]').length).toBe(0);
    fireEvent.click(screen.getByText("Accept"));
    await waitFor(() => expect(screen.getByText("accepted")).toBeInTheDocument());

    // 3. Clinical Handoff preview -> approve -> PDF
    fireEvent.click(screen.getByText("Clinical Handoff"));
    fireEvent.click(screen.getByText("Preview Clinical Summary"));
    await waitFor(() => expect(screen.getByText(/hdraft_meera/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Approve Summary for Export"));
    await waitFor(() => expect(screen.getByText(/Patient Approved/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Generate 1-Page Handoff PDF"));
    await waitFor(() => expect(screen.getByText("Download 1-Page PDF")).toBeInTheDocument());

    // 4. Desktop Companion consent flow
    fireEvent.click(screen.getByText("Desktop Companion"));
    await waitFor(() => expect(screen.getByText("Propose Calm Minimize")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Propose Calm Minimize"));
    await waitFor(() => expect(screen.getByText("Approve & Execute")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Approve & Execute"));
    await waitFor(() => expect(screen.getByText(/Calm Minimize applied/i)).toBeInTheDocument());
  });
});
