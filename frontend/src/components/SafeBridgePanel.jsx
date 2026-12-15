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
  proposed: "bg-[#FAF8F2] text-[#4B5850] border-[#D5D3C7]",
  accepted: "bg-[#E9F0EA] text-[#1F4D36] border-[#A9C2AE]",
  completed: "bg-emerald-100 text-emerald-900 border-emerald-300",
  declined: "bg-stone-100 text-stone-500 border-stone-200",
  skipped: "bg-amber-50 text-amber-800 border-amber-300",
  rescheduled: "bg-indigo-50 text-indigo-800 border-indigo-200",
};

export default function SafeBridgePanel({
  api,
  services,
  sessionId,
  patientAlias,
  language,
  activePlanId,
  agentState,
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

      let targetPlanId = activePlanId || nextRes?.plan_id;
      if (!targetPlanId && api.getSessionSafeBridge) {
        const sbSession = await api.getSessionSafeBridge(sessionId).catch(() => null);
        if (sbSession?.plan) {
          setPlan(sbSession.plan);
          onPlanSelected?.(sbSession.plan.plan_id);
          if (sbSession.next_activity) setNextInfo(sbSession.next_activity);
          targetPlanId = null;
        }
      }
      if (targetPlanId) {
        const p = await api.getSafeBridgePlan(targetPlanId);
        setPlan(p);
        onPlanSelected?.(p.plan_id);
      }
    } catch (err) {
      setErrorMsg(err.message);
    }
  }, [api, services?.healthcare?.available, sessionId, activePlanId, onPlanSelected, agentState?.refreshSeq]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (agentState?.safebridgeBundle?.plan) {
      setPlan(agentState.safebridgeBundle.plan);
      if (agentState.safebridgeBundle.next_activity) {
        setNextInfo(agentState.safebridgeBundle.next_activity);
      }
    }
  }, [agentState?.safebridgeBundle]);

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
      await api.updateActivityState(activityId, { state: nextState, ...extra });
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
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-6">
          <div className="flex items-center gap-3 text-amber-900">
            <AlertTriangle className="h-5 w-5" />
            <h2 className="text-base font-semibold">SafeBridge Backend Offline (Port 8003)</h2>
          </div>
          <p className="mt-2 text-sm text-[#4B5850]">
            Start the Healthcare &amp; SafeBridge service to manage adaptive waiting-period plans and check-ins.
          </p>
        </div>
      </div>
    );
  }

  const schedule = plan?.internal_ai_schedule || [];
  const completedCount = schedule.filter((a) => a.state === "completed").length;
  const progressPct = schedule.length > 0 ? Math.round((completedCount / schedule.length) * 100) : 0;

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
      <div className="rounded-2xl border border-[#E5E3D8] bg-white p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-bold text-[#1F2923]">
              <HeartPulse className="h-6 w-6 text-[#1F4D36]" />
              SafeBridge Waiting-Period Support
            </h1>
            <p className="mt-1 text-xs text-[#525E57]">
              Gentle, adaptive pacing for 3, 10, 20, or custom clinic waiting periods — no patient checklists or blame.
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
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition cursor-pointer ${
                  plan?.waiting_days === d
                    ? "bg-[#1F4D36] text-white"
                    : "border border-[#D5D3C7] bg-[#FAF8F2] text-[#1F2923] hover:border-[#A9C2AE]"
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
              className="w-16 rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-2 py-1.5 text-xs text-[#1F2923]"
            />
            <button
              type="button"
              disabled={loading}
              onClick={() => handleCreatePlan(waitDays)}
              className="rounded-lg bg-[#E9F0EA] px-3 py-1.5 text-xs font-semibold text-[#1F4D36] hover:bg-[#D6E5D8] cursor-pointer"
            >
              Build Custom Plan
            </button>
          </div>
        </div>

        {plan ? (
          <div className="mt-4 rounded-xl border border-[#E5E3D8] bg-[#FAF8F2] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-medium text-[#1F2923]">
                Active Plan <span className="font-mono font-semibold text-[#1F4D36]">{plan.plan_id}</span> • {plan.waiting_days} days ({plan.cadence_label}) • Pace:{" "}
                <strong className="uppercase">{plan.preferred_pace}</strong>
              </span>
              <span className="text-[#525E57]">
                {completedCount}/{schedule.length} conversations completed ({progressPct}%)
              </span>
            </div>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[#E5E3D8]">
              <div
                className="h-full rounded-full bg-[#1F4D36] transition-all duration-500"
                style={{ width: `${Math.max(progressPct, 4)}%` }}
              />
            </div>
          </div>
        ) : null}
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs text-rose-800">{errorMsg}</div>
      ) : null}

      {reassessedCare.length > 0 ? (
        <div className="rounded-2xl border border-rose-300 bg-rose-50/70 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-2 text-xs font-semibold text-rose-900">
              <ShieldAlert className="h-4 w-4" />
              Reassessed Affordable Care &amp; Immediate Escalation Ready
            </span>
            <button
              type="button"
              onClick={() => onOpenEscalation([], "Connect immediately with Tele-MANAS 14416 or Emergency 112.")}
              className="rounded-lg bg-[#9F1239] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#881337] cursor-pointer"
            >
              Open Tele-MANAS 14416 / 112
            </button>
          </div>
          <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
            {reassessedCare.map((alt) => (
              <div key={alt.provider_id} className="rounded-xl border border-rose-200 bg-white p-3 text-xs">
                <div className="font-semibold text-[#1F2923]">{alt.name}</div>
                <div className="mt-1 font-medium text-[#1F4D36]">
                  ₹{alt.fee_inr} (Simulated) • {alt.next_available_days}d wait
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Daily Check-In */}
        <div className="space-y-4 lg:col-span-5">
          <form onSubmit={handleSubmitCheckin} className="space-y-4 rounded-2xl border border-[#E5E3D8] bg-white p-5">
            <h3 className="text-sm font-semibold text-[#1F2923]">Daily Wellbeing Check-In</h3>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <label className="font-medium text-[#525E57]">Mood (1–10): {moodScore}</label>
                <input
                  type="range"
                  min={1}
                  max={10}
                  value={moodScore}
                  onChange={(e) => setMoodScore(Number(e.target.value))}
                  className="mt-1 w-full accent-[#1F4D36]"
                />
              </div>
              <div>
                <label className="font-medium text-[#525E57]">Difficulty (1–10): {funcDiff}</label>
                <input
                  type="range"
                  min={1}
                  max={10}
                  value={funcDiff}
                  onChange={(e) => setFuncDiff(Number(e.target.value))}
                  className="mt-1 w-full accent-[#6F9176]"
                />
              </div>
              <div>
                <label className="font-medium text-[#525E57]">Sleep Hours</label>
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  max={24}
                  value={sleepHours}
                  onChange={(e) => setSleepHours(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-2.5 py-1.5 text-[#1F2923]"
                />
              </div>
              <div>
                <label className="font-medium text-[#525E57]">Sleep Quality (1–5)</label>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={sleepQuality}
                  onChange={(e) => setSleepQuality(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-2.5 py-1.5 text-[#1F2923]"
                />
              </div>
            </div>

            <div className="text-xs">
              <label className="font-medium text-[#525E57]">Overall Difficulty Trend</label>
              <div className="mt-1.5 grid grid-cols-3 gap-2">
                {["improving", "stable", "worsening"].map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setTrend(t)}
                    className={`rounded-lg border py-1.5 font-medium capitalize transition cursor-pointer ${
                      trend === t
                        ? t === "worsening"
                          ? "border-rose-400 bg-rose-50 text-rose-800"
                          : "border-[#1F4D36] bg-[#E9F0EA] text-[#1F4D36]"
                        : "border-[#E5E3D8] bg-[#FAF8F2] text-[#525E57]"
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
              className="w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-xs text-[#1F2923] placeholder-stone-400 focus:border-[#1F4D36] focus:bg-white focus:outline-none"
            />

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-xl bg-[#1F4D36] py-2.5 text-xs font-semibold text-white hover:bg-[#163827] disabled:opacity-50 cursor-pointer"
            >
              Record Check-In &amp; Adapt Plan
            </button>

            {checkinFeedback?.progress_tracking ? (
              <div className="rounded-xl border border-[#D4DFD5] bg-[#F2F6F2] p-3 text-xs text-[#1F2923]">
                <div className="font-semibold text-[#1F4D36]">
                  Avg Mood: {checkinFeedback.progress_tracking.average_mood_score}/10 • Avg Sleep:{" "}
                  {checkinFeedback.progress_tracking.average_sleep_hours}h
                </div>
                <p className="mt-1 text-[#4B5850]">
                  {checkinFeedback.progress_tracking.conversational_followup_cue}
                </p>
              </div>
            ) : null}
          </form>

          <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
            <h3 className="text-sm font-semibold text-[#1F2923]">Wellbeing Trajectory ({checkins.length})</h3>
            {checkins.length === 0 ? (
              <p className="mt-2 text-xs text-[#525E57]">
                Submit a check-in above to track mood, sleep hours, and difficulty trends.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {checkins.slice(0, 5).map((c) => (
                  <div key={c.checkin_id} className="rounded-xl border border-[#E5E3D8] bg-[#FAF8F2] p-3 text-xs">
                    <div className="flex justify-between font-medium text-[#1F2923]">
                      <span>{c.checkin_date} ({c.difficulty_trend})</span>
                      <span>Mood {c.mood_score}/10 • Sleep {c.sleep_hours}h</span>
                    </div>
                    <div className="mt-1.5 grid grid-cols-2 gap-2">
                      <div className="h-1.5 rounded-full bg-[#E5E3D8]">
                        <div className="h-full rounded-full bg-[#1F4D36]" style={{ width: `${c.mood_score * 10}%` }} />
                      </div>
                      <div className="h-1.5 rounded-full bg-[#E5E3D8]">
                        <div className="h-full rounded-full bg-amber-600" style={{ width: `${c.functional_difficulty * 10}%` }} />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Conversational Activities */}
        <div className="space-y-4 lg:col-span-7">
          {nextInfo?.next_activity ? (
            <div className="rounded-2xl border border-[#A9C2AE] bg-[#F2F6F2] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1F4D36]">
                  <Sparkles className="h-4 w-4" />
                  Next Suitable AI Conversation Prompt (Day {nextInfo.next_activity.day_index})
                </span>
                {nextInfo.reminder_time ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#1F4D36]">
                    <Clock className="h-3 w-3" /> {nextInfo.reminder_time}
                  </span>
                ) : null}
              </div>
              <p className="mt-2 text-sm font-medium text-[#1F2923]">{nextInfo.conversation_prompt}</p>
              <p className="mt-1 text-xs text-[#525E57]">
                Bedtime/Grounding Cue: {nextInfo.next_activity.sleep_or_grounding_cue}
              </p>
            </div>
          ) : null}

          <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-[#1F2923]">Conversational Activities &amp; Reminders</h3>
              <div className="flex items-center gap-2 text-xs">
                <span className="text-[#525E57]">Reschedule time:</span>
                <input
                  type="time"
                  value={rescheduleTime}
                  onChange={(e) => setRescheduleTime(e.target.value)}
                  className="rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-2 py-1 text-[#1F2923]"
                />
              </div>
            </div>

            {schedule.length === 0 ? (
              <p className="mt-3 text-xs text-[#525E57]">
                Select a 3, 10, or 20-day waiting-period plan above to generate adaptive conversational prompts.
              </p>
            ) : (
              <div className="mt-3 max-h-[480px] space-y-3 overflow-y-auto pr-1">
                {schedule.map((act) => (
                  <div key={act.activity_id} className="rounded-xl border border-[#E5E3D8] bg-[#FAF8F2] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs font-semibold text-[#1F2923]">
                        {act.activity_type === "bedtime_routine" ? (
                          <Moon className="h-3.5 w-3.5 text-[#1F4D36]" />
                        ) : (
                          <Sparkles className="h-3.5 w-3.5 text-[#1F4D36]" />
                        )}
                        Day {act.day_index}: {act.title}
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] text-[#525E57]">{act.rescheduled_to || act.reminder_time}</span>
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                            STATE_BADGE[act.state] || STATE_BADGE.proposed
                          }`}
                        >
                          {act.state}
                        </span>
                      </div>
                    </div>

                    <p className="mt-2 text-xs text-[#1F2923]">{act.conversational_prompt}</p>
                    <p className="mt-1 text-[11px] text-[#525E57]">Suggestion: {act.micro_routine_suggestion}</p>

                    <div className="mt-3 flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "accepted")}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#A9C2AE] bg-[#E9F0EA] px-2.5 py-1 text-[11px] font-semibold text-[#1F4D36] hover:bg-[#D6E5D8] cursor-pointer"
                      >
                        <CheckCircle2 className="h-3 w-3" /> Accept
                      </button>
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "completed")}
                        className="inline-flex items-center gap-1 rounded-lg bg-[#1F4D36] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#163827] cursor-pointer"
                      >
                        <CheckCircle2 className="h-3 w-3" /> Completed
                      </button>
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "declined")}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#D5D3C7] bg-white px-2.5 py-1 text-[11px] text-[#525E57] hover:bg-stone-100 cursor-pointer"
                      >
                        <XCircle className="h-3 w-3" /> Decline gently
                      </button>
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, "skipped")}
                        className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11px] text-amber-800 hover:bg-amber-100 cursor-pointer"
                      >
                        <SkipForward className="h-3 w-3" /> Skip
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          handleActivityState(act.activity_id, "rescheduled", { rescheduled_to: rescheduleTime })
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-[#D5D3C7] bg-white px-2.5 py-1 text-[11px] text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
                      >
                        <CalendarClock className="h-3 w-3" /> Reschedule ({rescheduleTime})
                      </button>
                      <button
                        type="button"
                        onClick={() => handleActivityState(act.activity_id, act.state, { session_break: true })}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#D5D3C7] bg-white px-2.5 py-1 text-[11px] text-[#525E57] hover:bg-[#FAF8F2] cursor-pointer"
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
