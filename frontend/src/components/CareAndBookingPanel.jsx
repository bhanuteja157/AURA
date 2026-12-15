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
      <div className="rounded-2xl border border-amber-500/30 bg-[#0b1628]/90 p-6">
        <div className="flex items-center gap-3 text-amber-200">
          <AlertTriangle className="h-5 w-5" />
          <h2 className="text-base font-semibold">Healthcare & SafeBridge Backend Offline (Port 8003)</h2>
        </div>
        <p className="mt-2 text-sm text-slate-300">
          Start Tarun’s Healthcare Backend (`127.0.0.1:8003`) to search simulated care providers,
          book appointments, or manage SafeBridge plans.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Prototype Disclaimer */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-teal-500/25 bg-teal-950/30 px-4 py-3 text-xs text-teal-100">
        <span>
          <strong>SIMULATED PROTOTYPE DIRECTORY:</strong> Fees, wait times, and appointment slots are
          demonstration placeholders — never real hospital bookings.
        </span>
      </div>

      {/* Filters */}
      <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-200">
            <Filter className="h-4 w-4" /> Care Filters
          </span>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(CATEGORY_LABELS).map(([key, label]) => (
              <button
                key={key || "all"}
                type="button"
                onClick={() => setCategory(key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  category === key
                    ? "bg-teal-500 text-slate-950"
                    : "border border-slate-700 bg-slate-900/70 text-slate-300 hover:border-teal-400/50"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
            <label className="text-slate-400">Max Budget:</label>
            <select
              value={maxFee}
              onChange={(e) => setMaxFee(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-slate-100"
            >
              <option value="0">Free (₹0)</option>
              <option value="100">Up to ₹100</option>
              <option value="250">Up to ₹250</option>
              <option value="1000">Up to ₹1,000</option>
              <option value="">Any Budget</option>
            </select>
            <label className="text-slate-400">Max Wait:</label>
            <select
              value={maxWait}
              onChange={(e) => setMaxWait(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-slate-100"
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
            className="w-full rounded-xl border border-slate-700 bg-slate-900/70 px-3 py-2 text-xs text-white placeholder-slate-400 focus:border-teal-400 focus:outline-none"
          />
        </div>
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {errorMsg}
        </div>
      ) : null}

      {/* Latest Booking / Worsening Care Alternatives */}
      {bookingResult ? (
        <div className="rounded-2xl border border-emerald-400/40 bg-emerald-950/25 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-emerald-200">
              <CalendarCheck className="h-5 w-5" />
              Simulated Booking {bookingResult.confirmation_code}
            </div>
            <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[11px] text-emerald-200">
              SIMULATED • Wait {bookingResult.waiting_period_days} days
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-200">
            {bookingResult.provider?.name} • Scheduled {bookingResult.scheduled_date} ({bookingResult.consultation_mode}) •
            SafeBridge Plan <span className="font-mono text-teal-300">{bookingResult.safebridge_plan_id}</span>
          </p>

          {bookingResult.alternative_affordable_care?.length > 0 ? (
            <div className="mt-3 rounded-xl border border-amber-400/35 bg-amber-500/10 p-3">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-200">
                <ShieldAlert className="h-4 w-4" />
                Earlier Affordable Care Alternatives (Reassessed for Worsening Difficulties)
              </div>
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                {bookingResult.alternative_affordable_care.map((alt) => (
                  <div key={alt.provider_id} className="rounded-lg bg-slate-900/80 p-2.5 text-xs">
                    <div className="font-semibold text-white">{alt.name}</div>
                    <div className="mt-1 text-teal-300">
                      ₹{alt.fee_inr} (Simulated) • {alt.next_available_days}d wait
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Active Simulated Appointments */}
      {appointments.length > 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
          <h3 className="text-sm font-semibold text-teal-100">Your Session Appointments (Simulated)</h3>
          <div className="mt-3 space-y-2">
            {appointments.map((a) => (
              <div
                key={a.appointment_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-900/60 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <span className="font-semibold text-white">{a.provider?.name}</span>
                  <span className="ml-2 font-mono text-teal-300">{a.confirmation_code}</span>
                  <div className="text-slate-400">
                    {a.scheduled_date} • {a.waiting_period_days}d wait • Trend: {a.difficulty_trend}
                  </div>
                </div>
                {a.difficulty_trend !== "worsening" ? (
                  <button
                    type="button"
                    onClick={() => handleReportWorsening(a.appointment_id)}
                    className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 font-medium text-rose-200 hover:bg-rose-500/25"
                  >
                    Report Worsening Difficulties
                  </button>
                ) : (
                  <span className="rounded-full bg-rose-500/20 px-2.5 py-1 text-[11px] font-medium text-rose-200">
                    Reassessed • Tele-MANAS 14416 Ready
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {/* Provider Grid */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {providers.map((p) => (
          <div
            key={p.provider_id}
            className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4 transition hover:border-teal-500/40"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <span className="rounded-full bg-teal-500/15 px-2.5 py-0.5 text-[10px] font-semibold uppercase text-teal-200">
                  {CATEGORY_LABELS[p.category] || p.category}
                </span>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300">
                  Simulated
                </span>
              </div>
              <h3 className="mt-2.5 flex items-start gap-2 text-sm font-semibold text-white">
                <Building2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-300" />
                {p.name}
              </h3>
              <p className="mt-1 text-xs text-slate-400">{p.address}</p>

              <div className="mt-3 flex flex-wrap gap-3 text-xs text-slate-200">
                <span className="inline-flex items-center gap-1">
                  <IndianRupee className="h-3.5 w-3.5 text-emerald-300" />
                  ₹{p.fee_inr} (Simulated)
                </span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5 text-cyan-300" />
                  {p.next_available_days}d wait
                </span>
              </div>
              <p className="mt-2 text-[11px] text-slate-400">
                Languages: {p.languages.join(", ")} • Modes: {p.consultation_modes.join(", ")}
              </p>
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={() => handleBookSimulated(p)}
              className="mt-4 w-full rounded-xl bg-teal-500/90 px-3 py-2 text-xs font-semibold text-slate-950 transition hover:bg-teal-400 disabled:opacity-50"
            >
              Book Simulated Appointment
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
