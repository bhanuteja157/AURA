import React, { useCallback, useEffect, useState } from "react";
import {
  HeartPulse,
  Moon,
  Clock,
  Sparkles,
  CheckCircle2,
  XCircle,
  SkipForward,
  CalendarClock,
  Coffee,
  AlertTriangle,
  ShieldAlert,
} from "lucide-react";

const STATE_BADGE = {
  proposed: "bg-slate-800 text-slate-200 border-slate-700",
  accepted: "bg-sky-500/20 text-sky-200 border-sky-400/40",
  completed: "bg-emerald-500/20 text-emerald-200 border-emerald-400/40",
  declined: "bg-slate-800/60 text-slate-400 border-slate-700",
  skipped: "bg-amber-500/15 text-amber-200 border-amber-400/30",
  rescheduled: "bg-indigo-500/20 text-indigo-200 border-indigo-400/40",
};

export default function SafeBridgePanel({
  api,
  services,
  sessionId,
  patientAlias,
  language,
  activePlanId,
  onPlanSelected,
  onOpenEscalation,
}) {
  const [waitDays, setWaitDays] = useState(10);
  const [plan, setPlan] = useState(null);
  const [nextInfo, setNextInfo] = useState(null);
  const [checkins, setCheckins] = useState([]);
  const [reassessedCare, setReassessedCare] = useState([]);
  const [rescheduleTime, setRescheduleTime] = useState("22:00");
  const [errorMsg, setErrorMsg] = useState("");
  const [loading, setLoading] = useState(false);

  // Daily check-in form state
  const [moodScore, setMoodScore] = useState(6);
  const [sleepHours, setSleepHours] = useState(6.5);
  const [sleepQuality, setSleepQuality] = useState(3);
  const [funcDiff, setFuncDiff] = useState(5);
  const [trend, setTrend] = useState("stable");
  const [symptomNotes, setSymptomNotes] = useState("");
  const [checkinFeedback, setCheckinFeedback] = useState(null);

  const loadAll = useCallback(async () => {
    if (!services?.healthcare?.available) return;
    setErrorMsg("");
    try {
      const [chkRes, nextRes] = await Promise.all([
        api.listCheckins(sessionId),
        api.getNextSafeBridgeActivity({ sessionId }).catch(() => null),
      ]);
      setCheckins(chkRes.checkins || []);
      setNextInfo(nextRes);
      if (nextRes?.reassessed_care_options?.length) {
        setReassessedCare(nextRes.reassessed_care_options);
      }

      const targetPlanId = activePlanId || nextRes?.plan_id;
      if (targetPlanId) {
        const p = await api.getSafeBridgePlan(targetPlanId);
        setPlan(p);
        onPlanSelected?.(p.plan_id);
      }
    } catch (err) {
      setErrorMsg(err.message);
    }
  }, [api, services?.healthcare?.available, sessionId, activePlanId, onPlanSelected]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCreatePlan = async (days) => {
    setLoading(true);
    setErrorMsg("");
    try {
      const created = await api.createSafeBridgePlan({
        session_id: sessionId,
        patient_id: patientAlias || "anonymous_local",
        waiting_days: days,
        difficulty_trend: trend,
        primary_concerns: symptomNotes ? [symptomNotes] : ["waiting period emotional load"],
        language,
        preferred_pace: trend === "worsening" ? "gentle" : "balanced",
      });
      setPlan(created);
      onPlanSelected?.(created.plan_id);
      const nxt = await api.getNextSafeBridgeActivity({ sessionId });
      setNextInfo(nxt);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleActivityState = async (activityId, nextState, extra = {}) => {
    setLoading(true);
    setErrorMsg("");
    try {
      await api.updateActivityState(activityId, {
        state: nextState,
        ...extra,
      });
      await loadAll();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitCheckin = async (e) => {
    e.preventDefault();
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.submitCheckin({
        session_id: sessionId,
        patient_id: patientAlias || "anonymous_local",
        mood_score: Number(moodScore),
        sleep_hours: Number(sleepHours),
        sleep_quality: Number(sleepQuality),
        functional_difficulty: Number(funcDiff),
        difficulty_trend: trend,
        symptom_notes: symptomNotes,
        language,
      });
      setCheckinFeedback(res);
      if (res.alternative_affordable_care?.length) {
        setReassessedCare(res.alternative_affordable_care);
      }
      await loadAll();
      if (res.escalation_required) {
        onOpenEscalation(
          res.helpline_resources,
          "SafeBridge check-in indicates elevated or worsening difficulties. Faster affordable care options and Tele-MANAS (14416) are ready."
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
          <h2 className="text-base font-semibold">SafeBridge Backend Offline (Port 8003)</h2>
        </div>
        <p className="mt-2 text-sm text-slate-300">
          Start Tarun’s Healthcare & SafeBridge service (`127.0.0.1:8003`) to manage adaptive
          waiting-period plans and check-ins.
        </p>
      </div>
    );
  }

  const schedule = plan?.internal_ai_schedule || [];
  const completedCount = schedule.filter((a) => a.state === "completed").length;
  const progressPct = schedule.length > 0 ? Math.round((completedCount / schedule.length) * 100) : 0;

  return (
    <div className="space-y-5">
      {/* Header & Adaptive Wait Generator */}
      <div className="rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <HeartPulse className="h-5 w-5 text-teal-300" />
              SafeBridge Adaptive Waiting-Period Support
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              Natural conversational pacing for 3, 10, 20, or any waiting period — zero patient-facing checkboxes.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {[3, 10, 20].map((d) => (
              <button
                key={d}
                type="button"
                disabled={loading}
                onClick={() => {
                  setWaitDays(d);
                  handleCreatePlan(d);
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  plan?.waiting_days === d
                    ? "bg-teal-500 text-slate-950"
                    : "border border-slate-700 bg-slate-900 text-slate-200 hover:border-teal-400/50"
                }`}
              >
                {d}-Day Plan
              </button>
            ))}
            <input
              type="number"
              min={1}
              max={90}
              value={waitDays}
              onChange={(e) => setWaitDays(Number(e.target.value) || 1)}
              className="w-16 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
            />
            <button
              type="button"
              disabled={loading}
              onClick={() => handleCreatePlan(waitDays)}
              className="rounded-lg bg-cyan-500/20 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/30"
            >
              Build Custom Plan
            </button>
          </div>
        </div>

        {plan ? (
          <div className="mt-4 rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-teal-200">
                Active Plan <span className="font-mono">{plan.plan_id}</span> • {plan.waiting_days} days ({plan.cadence_label}) • Pace:{" "}
                <strong className="uppercase">{plan.preferred_pace}</strong>
              </span>
              <span className="text-slate-300">
                {completedCount}/{schedule.length} conversations completed ({progressPct}%)
              </span>
            </div>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-teal-400 to-cyan-400 transition-all duration-500"
                style={{ width: `${Math.max(progressPct, 4)}%` }}
              />
            </div>
          </div>
        ) : null}
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {errorMsg}
        </div>
      ) : null}

      {/* Reassessed Affordable Care on Worsening */}
      {reassessedCare.length > 0 ? (
        <div className="rounded-2xl border border-rose-400/35 bg-rose-950/20 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-2 text-xs font-semibold text-rose-200">
              <ShieldAlert className="h-4 w-4" />
              Reassessed Affordable Care & Immediate Escalation Ready
            </span>
            <button
              type="button"
              onClick={() => onOpenEscalation([], "Connect immediately with Tele-MANAS 14416 or Emergency 112.")}
              className="rounded-lg bg-rose-500 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-400"
            >
              Open Tele-MANAS 14416 / 112
            </button>
          </div>
          <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
            {reassessedCare.map((alt) => (
              <div key={alt.provider_id} className="rounded-xl bg-slate-900/80 p-3 text-xs">
                <div className="font-semibold text-white">{alt.name}</div>
                <div className="mt-1 text-teal-300">
                  ₹{alt.fee_inr} (Simulated) • {alt.next_available_days}d wait
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Daily Check-In & Progress Visualization */}
        <div className="space-y-4 lg:col-span-5">
          <form
            onSubmit={handleSubmitCheckin}
            className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-5 space-y-3.5"
          >
            <h3 className="text-sm font-semibold text-teal-100">Daily Wellbeing Check-In</h3>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <label className="text-slate-400">Mood (1–10): {moodScore}</label>
                <input
                  type="range"
                  min={1}
                  max={10}
                  value={moodScore}
                  onChange={(e) => setMoodScore(Number(e.target.value))}
                  className="mt-1 w-full accent-teal-400"
                />
              </div>
              <div>
                <label className="text-slate-400">Difficulty (1–10): {funcDiff}</label>
                <input
                  type="range"
                  min={1}
                  max={10}
                  value={funcDiff}
                  onChange={(e) => setFuncDiff(Number(e.target.value))}
                  className="mt-1 w-full accent-cyan-400"
                />
              </div>
              <div>
                <label className="text-slate-400">Sleep Hours</label>
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  max={24}
                  value={sleepHours}
                  onChange={(e) => setSleepHours(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                />
              </div>
              <div>
                <label className="text-slate-400">Sleep Quality (1–5)</label>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={sleepQuality}
                  onChange={(e) => setSleepQuality(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                />
              </div>
            </div>

            <div className="text-xs">
              <label className="text-slate-400">Overall Difficulty Trend</label>
              <div className="mt-1.5 grid grid-cols-3 gap-2">
                {["improving", "stable", "worsening"].map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setTrend(t)}
                    className={`rounded-lg border py-1.5 capitalize transition ${
                      trend === t
                        ? t === "worsening"
                          ? "border-rose-400 bg-rose-500/20 text-rose-100"
                          : "border-teal-400 bg-teal-500/20 text-teal-100"
                        : "border-slate-700 bg-slate-900 text-slate-300"
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>

            <textarea
              value={symptomNotes}
              onChange={(e) => setSymptomNotes(e.target.value)}
              rows={2}
              placeholder="How did sleep or daily tasks feel today?"
              className="w-full rounded-xl border border-slate-700 bg-slate-900/70 px-3 py-2 text-xs text-white placeholder-slate-400 focus:border-teal-400 focus:outline-none"
            />

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-xl bg-teal-500 py-2.5 text-xs font-semibold text-slate-950 hover:bg-teal-400 disabled:opacity-50"
            >
              Record Check-In & Adapt Plan
            </button>

            {checkinFeedback?.progress_tracking ? (
              <div className="rounded-xl border border-teal-500/25 bg-teal-950/30 p-3 text-xs text-teal-100">
                <div>
                  Avg Mood: {checkinFeedback.progress_tracking.average_mood_score}/10 • Avg Sleep:{" "}
                  {checkinFeedback.progress_tracking.average_sleep_hours}h
                </div>
                <p className="mt-1 text-slate-300">
                  {checkinFeedback.progress_tracking.conversational_followup_cue}
                </p>
              </div>
            ) : null}
          </form>

          {/* Progress Visualization */}
          <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
            <h3 className="text-sm font-semibold text-teal-100">Wellbeing Trajectory ({checkins.length})</h3>
            {checkins.length === 0 ? (
              <p className="mt-2 text-xs text-slate-400">
                Submit a check-in above to track mood, sleep hours, and difficulty trends.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {checkins.slice(0, 5).map((c) => (
                  <div key={c.checkin_id} className="rounded-xl bg-slate-900/70 p-2.5 text-xs">
                    <div className="flex justify-between text-slate-300">
                      <span>{c.checkin_date} ({c.difficulty_trend})</span>
                      <span>Mood {c.mood_score}/10 • Sleep {c.sleep_hours}h</span>
                    </div>
                    <div className="mt-1.5 grid grid-cols-2 gap-2">
                      <div className="h-1.5 rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-teal-400"
                          style={{ width: `${c.mood_score * 10}%` }}
                        />
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-amber-400"
                          style={{ width: `${c.functional_difficulty * 10}%` }}
                        />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Conversational SafeBridge Activities (NO checkboxes) */}
        <div className="space-y-4 lg:col-span-7">
          {nextInfo?.next_activity ? (
            <div className="rounded-2xl border border-cyan-400/35 bg-cyan-950/25 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-cyan-200">
                  <Sparkles className="h-4 w-4" />
                  Next Suitable AI Conversation Prompt (Day {nextInfo.next_activity.day_index})
                </span>
                {nextInfo.reminder_time ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-cyan-500/20 px-2.5 py-0.5 text-[11px] text-cyan-100">
                    <Clock className="h-3 w-3" /> {nextInfo.reminder_time}
                  </span>
                ) : null}
              </div>
              <p className="mt-2 text-sm text-white">{nextInfo.conversation_prompt}</p>
              <p className="mt-1 text-xs text-slate-300">
                Bedtime/Grounding Cue: {nextInfo.next_activity.sleep_or_grounding_cue}
              </p>
            </div>
          ) : null}

          <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-teal-100">
                Conversational Activities & Reminders
              </h3>
              <div className="flex items-center gap-2 text-xs">
                <span className="text-slate-400">Reschedule time:</span>
                <input
                  type="time"
                  value={rescheduleTime}
                  onChange={(e) => setRescheduleTime(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-white"
                />
              </div>
            </div>

            {schedule.length === 0 ? (
              <p className="mt-3 text-xs text-slate-400">
                Select a 3, 10, or 20-day waiting-period plan above to generate adaptive conversational prompts.
              </p>
            ) : (
              <div className="mt-3 max-h-[460px] space-y-3 overflow-y-auto pr-1">
                {schedule.map((act) => (
                  <div
                    key={act.activity_id}
                    className="rounded-xl border border-slate-800 bg-slate-900/65 p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs font-semibold text-white">
                        {act.activity_type === "bedtime_routine" ? (
                          <Moon className="h-3.5 w-3.5 text-indigo-300" />
                        ) : (
                          <Sparkles className="h-3.5 w-3.5 text-teal-300" />
                        )}
                        Day {act.day_index}: {act.title}
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] text-slate-400">
                          {act.rescheduled_to || act.reminder_time}
                        </span>
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                            STATE_BADGE[act.state] || STATE_BADGE.proposed
                          }`}
                        >
                          {act.state}
                        </span>
                      </div>
                    </div>

                    <p className="mt-2 text-xs text-slate-200">{act.conversational_prompt}</p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Suggestion: {act.micro_routine_suggestion}
                    </p>

                    <div className="mt-3 flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "accepted")}
                        className="inline-flex items-center gap-1 rounded-lg bg-sky-500/20 px-2.5 py-1 text-[11px] font-medium text-sky-200 hover:bg-sky-500/30"
                      >
                        <CheckCircle2 className="h-3 w-3" /> Accept
                      </button>
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "completed")}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-500/30"
                      >
                        <CheckCircle2 className="h-3 w-3" /> Completed
                      </button>
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "declined")}
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-2.5 py-1 text-[11px] text-slate-300 hover:bg-slate-700"
                      >
                        <XCircle className="h-3 w-3" /> Decline gently
                      </button>
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "skipped")}
                        className="inline-flex items-center gap-1 rounded-lg bg-amber-500/15 px-2.5 py-1 text-[11px] text-amber-200 hover:bg-amber-500/25"
                      >
                        <SkipForward className="h-3 w-3" /> Skip
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          handleActivityState(act.activity_id, "rescheduled", {
                            rescheduled_to: rescheduleTime,
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-lg bg-indigo-500/20 px-2.5 py-1 text-[11px] text-indigo-200 hover:bg-indigo-500/30"
                      >
                        <CalendarClock className="h-3 w-3" /> Reschedule ({rescheduleTime})
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          handleActivityState(act.activity_id, act.state, { session_break: true })
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
                      >
                        <Coffee className="h-3 w-3" /> Pause / Break
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
