import React, { useCallback, useEffect, useState } from "react";
import {
  Building2,
  CalendarCheck,
  Filter,
  AlertTriangle,
  IndianRupee,
  Clock,
  ShieldAlert,
} from "lucide-react";

const CATEGORY_LABELS = {
  "": "All Providers",
  government_hospital: "Government",
  medical_college: "Medical College",
  ngo: "NGO",
  private_hospital: "Private",
};

export default function CareAndBookingPanel({
  api,
  services,
  sessionId,
  patientAlias,
  language,
  agentState,
  pendingConfirmation,
  onAskAura,
  onOpenEscalation,
  onAppointmentCreated,
}) {
  const [providers, setProviders] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [category, setCategory] = useState("");
  const [maxFee, setMaxFee] = useState("250");
  const [maxWait, setMaxWait] = useState("");
  const [symptoms, setSymptoms] = useState("");
  const [bookingResult, setBookingResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [confirmCancelId, setConfirmCancelId] = useState(null);
  const [earlierOptionsMap, setEarlierOptionsMap] = useState({});

  const loadCare = useCallback(async () => {
    if (!services?.healthcare?.available) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const [provRes, apptRes] = await Promise.all([
        api.getProviders({
          category,
          max_fee: maxFee === "" ? null : Number(maxFee),
          max_wait_days: maxWait === "" ? null : Number(maxWait),
        }),
        api.listAppointments(sessionId),
      ]);
      setProviders(provRes.providers || []);
      setAppointments(apptRes.appointments || []);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  }, [api, services?.healthcare?.available, category, maxFee, maxWait, sessionId]);

  useEffect(() => {
    loadCare();
  }, [loadCare]);

  useEffect(() => {
    if (!agentState) return;
    if (agentState.providerFilters) {
      const f = agentState.providerFilters;
      if (f.category !== undefined && f.category !== null) setCategory(f.category);
      if (f.max_fee !== undefined && f.max_fee !== null) setMaxFee(String(f.max_fee));
    }
    if (Array.isArray(agentState.providers)) {
      setProviders(agentState.providers);
    }
    if (Array.isArray(agentState.appointments)) {
      setAppointments(agentState.appointments);
    }
    if (agentState.latestAppointment) {
      setBookingResult(agentState.latestAppointment);
    }
  }, [agentState]);

  const handleConfirmCancel = async (appointmentId) => {
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.cancelAppointment(appointmentId, {
        session_id: sessionId,
        confirmed: true,
        reason: "Cancelled by patient from Care & Booking.",
      });
      setBookingResult(res);
      setConfirmCancelId(null);
      await loadCare();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleFindEarlier = async (appointmentId) => {
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.getEarlierAppointmentOptions(appointmentId, sessionId);
      setEarlierOptionsMap((prev) => ({ ...prev, [appointmentId]: res.earlier_options || [] }));
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleRescheduleEarlier = async (appointmentId, providerId) => {
    setLoading(true);
    setErrorMsg("");
    try {
      const updated = await api.rescheduleAppointment(appointmentId, {
        session_id: sessionId,
        provider_id: providerId,
        confirmed: true,
      });
      setBookingResult(updated);
      setEarlierOptionsMap((prev) => ({ ...prev, [appointmentId]: null }));
      await loadCare();
      onAppointmentCreated?.(updated);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleBookSimulated = async (provider) => {
    setLoading(true);
    setErrorMsg("");
    try {
      const mode = provider.consultation_modes.includes("telehealth")
        ? "telehealth"
        : provider.consultation_modes[0] || "in_person";
      const appt = await api.createAppointment({
        session_id: sessionId,
        patient_id: patientAlias || "anonymous_local",
        provider_id: provider.provider_id,
        consultation_mode: mode,
        budget_max_inr: maxFee === "" ? null : Number(maxFee),
        symptoms_summary: symptoms || "Supportive consultation requested",
        difficulty_trend: "stable",
        language,
      });
      setBookingResult(appt);
      await loadCare();
      onAppointmentCreated?.(appt);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleReportWorsening = async (appointmentId) => {
    setLoading(true);
    setErrorMsg("");
    try {
      const updated = await api.updateAppointment(appointmentId, {
        difficulty_trend: "worsening",
        budget_max_inr: maxFee === "" ? 250 : Number(maxFee),
      });
      setBookingResult(updated);
      await loadCare();
      if (updated.escalation_required) {
        onOpenEscalation(
          updated.helpline_resources,
          "Worsening difficulties reported — faster affordable alternatives and Tele-MANAS (14416) are ready below."
        );
      }
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  if (!services?.healthcare?.available) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-6">
          <div className="flex items-center gap-3 text-amber-900">
            <AlertTriangle className="h-5 w-5" />
            <h2 className="text-base font-semibold">Healthcare &amp; SafeBridge Backend Offline (Port 8003)</h2>
          </div>
          <p className="mt-2 text-sm text-[#4B5850]">
            Start the Healthcare Backend (`127.0.0.1:8003` or unified port `8000`) to search
            simulated care providers, book demonstration slots, or manage SafeBridge plans.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#E5E3D8] bg-white p-6">
        <div>
          <h1 className="text-2xl font-bold text-[#1F2923]">Care &amp; Affordable Booking</h1>
          <p className="mt-1 text-xs leading-relaxed text-[#525E57]">
            Discover public clinics, medical colleges, NGOs, and hospitals filtered by cost, wait time, and language.
          </p>
        </div>
        <div className="rounded-xl border border-[#D4DFD5] bg-[#F2F6F2] px-4 py-2.5 text-xs text-[#1F4D36]">
          <strong>SIMULATED PROTOTYPE DIRECTORY:</strong> Fees, slots, and appointments are demonstration data, never live hospital bookings.
        </div>
      </div>

      {/* Filters */}
      <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5 shadow-2xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1F4D36]">
            <Filter className="h-4 w-4" /> Care Filters
          </span>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(CATEGORY_LABELS).map(([key, label]) => (
              <button
                key={key || "all"}
                type="button"
                onClick={() => setCategory(key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition cursor-pointer ${
                  category === key
                    ? "bg-[#1F4D36] text-white"
                    : "border border-[#E5E3D8] bg-[#FAF8F2] text-[#4B5850] hover:border-[#A9C2AE]"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
            <label className="text-[#525E57]">Max Budget:</label>
            <select
              value={maxFee}
              onChange={(e) => setMaxFee(e.target.value)}
              className="rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-2.5 py-1.5 text-[#1F2923]"
            >
              <option value="0">Free (₹0)</option>
              <option value="100">Up to ₹100</option>
              <option value="250">Up to ₹250</option>
              <option value="1000">Up to ₹1,000</option>
              <option value="">Any Budget</option>
            </select>
            <label className="text-[#525E57]">Max Wait:</label>
            <select
              value={maxWait}
              onChange={(e) => setMaxWait(e.target.value)}
              className="rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-2.5 py-1.5 text-[#1F2923]"
            >
              <option value="">Any Wait</option>
              <option value="3">Within 3 days</option>
              <option value="10">Within 10 days</option>
              <option value="20">Within 20 days</option>
            </select>
          </div>
        </div>

        <div className="mt-3">
          <input
            type="text"
            value={symptoms}
            onChange={(e) => setSymptoms(e.target.value)}
            placeholder="Optional note for booking (e.g., trouble sleeping, overwhelm before exams)"
            className="w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-xs text-[#1F2923] placeholder-stone-400 focus:border-[#1F4D36] focus:bg-white focus:outline-none"
          />
        </div>
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs text-rose-800">{errorMsg}</div>
      ) : null}

      {bookingResult ? (
        <div className="rounded-2xl border border-[#8AA68F] bg-[#F2F6F2] p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#1F4D36]">
              <CalendarCheck className="h-5 w-5" />
              Simulated Booking {bookingResult.confirmation_code}
            </div>
            <span className="rounded-full bg-[#1F4D36] px-2.5 py-0.5 text-[11px] font-medium text-white">
              SIMULATED • Wait {bookingResult.waiting_period_days} days
            </span>
          </div>
          <p className="mt-1.5 text-xs text-[#1F2923]">
            {bookingResult.provider?.name} • Scheduled {bookingResult.scheduled_date} ({bookingResult.consultation_mode}) •
            SafeBridge Plan <span className="font-mono font-semibold text-[#1F4D36]">{bookingResult.safebridge_plan_id}</span>
          </p>

          {bookingResult.alternative_affordable_care?.length > 0 ? (
            <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 p-3">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-900">
                <ShieldAlert className="h-4 w-4" />
                Earlier Affordable Care Alternatives (Reassessed for Worsening Difficulties)
              </div>
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                {bookingResult.alternative_affordable_care.map((alt) => (
                  <div key={alt.provider_id} className="rounded-lg border border-amber-200 bg-white p-2.5 text-xs">
                    <div className="font-semibold text-[#1F2923]">{alt.name}</div>
                    <div className="mt-1 font-medium text-[#1F4D36]">
                      ₹{alt.fee_inr} (Simulated) • {alt.next_available_days}d wait
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {appointments.length > 0 ? (
        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <h3 className="text-sm font-semibold text-[#1F2923]">Your Session Appointments (Simulated)</h3>
          <div className="mt-3 space-y-2">
            {appointments.map((a) => (
              <div
                key={a.appointment_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E5E3D8] bg-[#FAF8F2] px-4 py-3 text-xs"
              >
                <div>
                  <span className="font-semibold text-[#1F2923]">{a.provider?.name}</span>
                  <span className="ml-2 font-mono font-semibold text-[#1F4D36]">{a.confirmation_code}</span>
                  <span className="ml-2 rounded-full bg-[#E9F0EA] px-2 py-0.5 text-[10px] font-medium text-[#1F4D36]">
                    {a.status}
                  </span>
                  <div className="text-[#525E57]">
                    {a.scheduled_date} • {a.waiting_period_days}d wait • Trend: {a.difficulty_trend}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {a.status !== "cancelled" ? (
                    <>
                      <button
                        type="button"
                        onClick={() => handleFindEarlier(a.appointment_id)}
                        className="rounded-lg border border-[#DCE5DD] bg-white px-2.5 py-1.5 font-medium text-[#1F4D36] hover:bg-[#F3F8F4] cursor-pointer"
                      >
                        Find Earlier Option
                      </button>
                      {confirmCancelId === a.appointment_id ? (
                        <button
                          type="button"
                          onClick={() => handleConfirmCancel(a.appointment_id)}
                          className="rounded-lg bg-rose-700 px-2.5 py-1.5 font-semibold text-white hover:bg-rose-800 cursor-pointer"
                        >
                          Confirm Cancel
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmCancelId(a.appointment_id)}
                          className="rounded-lg border border-[#E5DFC8] bg-white px-2.5 py-1.5 font-medium text-[#525E57] hover:bg-[#F5F5EE] cursor-pointer"
                        >
                          Cancel
                        </button>
                      )}
                    </>
                  ) : null}
                  {a.difficulty_trend !== "worsening" && a.status !== "cancelled" ? (
                    <button
                      type="button"
                      onClick={() => handleReportWorsening(a.appointment_id)}
                      className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 font-semibold text-rose-800 hover:bg-rose-100 cursor-pointer"
                    >
                      Report Worsening Difficulties
                    </button>
                  ) : a.difficulty_trend === "worsening" ? (
                    <span className="rounded-full bg-rose-100 px-2.5 py-1 text-[11px] font-semibold text-rose-800">
                      Reassessed • Tele-MANAS 14416 Ready
                    </span>
                  ) : null}
                </div>
                {Array.isArray(earlierOptionsMap[a.appointment_id]) && a.status !== "cancelled" ? (
                  <div className="mt-2 w-full rounded-lg border border-[#DCE5DD] bg-white p-2.5">
                    {earlierOptionsMap[a.appointment_id].length > 0 ? (
                      <div className="space-y-1.5">
                        <div className="font-semibold text-[#1F2923]">Faster Simulated Options:</div>
                        {earlierOptionsMap[a.appointment_id].slice(0, 2).map((opt) => (
                          <div key={opt.provider_id} className="flex flex-wrap items-center justify-between gap-2">
                            <span>
                              {opt.name} ({opt.next_available_days}d wait • INR {opt.fee_inr})
                            </span>
                            <button
                              type="button"
                              onClick={() => handleRescheduleEarlier(a.appointment_id, opt.provider_id)}
                              className="rounded-md bg-[#1F4D36] px-2.5 py-1 text-white hover:bg-[#173A28] cursor-pointer"
                            >
                              Confirm Switch
                            </button>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <span className="text-[#525E57]">No shorter waiting period options found right now.</span>
                    )}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        </div>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {providers.map((p) => (
          <div
            key={p.provider_id}
            className="flex flex-col justify-between rounded-2xl border border-[#E5E3D8] bg-white p-5 transition hover:border-[#A9C2AE]"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <span className="rounded-full bg-[#E9F0EA] px-2.5 py-0.5 text-[10px] font-semibold uppercase text-[#1F4D36]">
                  {CATEGORY_LABELS[p.category] || p.category}
                </span>
                <span className="rounded bg-[#FAF8F2] px-2 py-0.5 text-[10px] font-medium text-[#525E57]">
                  Simulated
                </span>
              </div>
              <h3 className="mt-3 flex items-start gap-2 text-sm font-semibold text-[#1F2923]">
                <Building2 className="mt-0.5 h-4 w-4 shrink-0 text-[#1F4D36]" />
                {p.name}
              </h3>
              <p className="mt-1 text-xs text-[#525E57]">{p.address}</p>

              <div className="mt-3 flex flex-wrap gap-3 text-xs font-medium text-[#1F2923]">
                <span className="inline-flex items-center gap-1">
                  <IndianRupee className="h-3.5 w-3.5 text-[#1F4D36]" />
                  ₹{p.fee_inr} (Simulated)
                </span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5 text-[#525E57]" />
                  {p.next_available_days}d wait
                </span>
              </div>
              <p className="mt-2 text-[11px] text-[#525E57]">
                Languages: {p.languages.join(", ")} • Modes: {p.consultation_modes.join(", ")}
              </p>
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={() => handleBookSimulated(p)}
              className="mt-4 w-full rounded-xl bg-[#1F4D36] px-3 py-2.5 text-xs font-semibold text-white transition hover:bg-[#163827] disabled:opacity-50 cursor-pointer"
            >
              Book Simulated Appointment
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
