import React, { useCallback, useEffect, useState } from "react";
import {
  Monitor,
  ShieldCheck,
  ShieldX,
  OctagonAlert,
  Moon,
  Sparkles,
  Clock,
  RefreshCw,
  AlertTriangle,
  BookOpen,
} from "lucide-react";

export default function DesktopActionsPanel({ api, services, sessionId }) {
  const [statusData, setStatusData] = useState(null);
  const [calmData, setCalmData] = useState(null);
  const [winddownData, setWinddownData] = useState(null);
  const [timerData, setTimerData] = useState(null);
  const [pendingProposal, setPendingProposal] = useState(null);
  const [actionResult, setActionResult] = useState(null);
  const [offloadFolder, setOffloadFolder] = useState("documents");
  const [errorMsg, setErrorMsg] = useState("");
  const [loading, setLoading] = useState(false);

  const loadDesktopState = useCallback(async () => {
    if (!services?.desktop?.available) return;
    setErrorMsg("");
    try {
      const [st, calm, wd, tm] = await Promise.all([
        api.getDesktopStatus(),
        api.analyzeCalmWorkspace(),
        api.checkNightWinddown(),
        api.getDesktopSessionTimer(),
      ]);
      setStatusData(st);
      setCalmData(calm);
      setWinddownData(wd);
      setTimerData(tm);
    } catch (err) {
      setErrorMsg(err.message);
    }
  }, [api, services?.desktop?.available]);

  useEffect(() => {
    loadDesktopState();
  }, [loadDesktopState]);

  const proposeAction = async (actionType, target = "", goal = "", params = {}) => {
    setLoading(true);
    setErrorMsg("");
    setActionResult(null);
    try {
      const prop = await api.proposeDesktopAction({
        session_id: sessionId,
        source: "frontend",
        goal: goal || `Run ${actionType}`,
        action_type: actionType,
        target,
        params,
        requires_confirmation: true,
      });
      setPendingProposal(prop);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleDecision = async (approved) => {
    if (!pendingProposal) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.confirmDesktopAction({
        approval_token: pendingProposal.approval_token,
        proposal_id: pendingProposal.proposal_id,
        approved,
        reason: approved ? "Approved by user in AURA UI" : "Rejected by user in AURA UI",
      });
      setActionResult(res);
      setPendingProposal(null);
      await loadDesktopState();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleEmergencyStop = async () => {
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.stopDesktopAutomation();
      setPendingProposal(null);
      setActionResult(res);
      await loadDesktopState();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleTimerAction = async (action) => {
    setErrorMsg("");
    try {
      if (action === "start_session") {
        await api.startDesktopSession({
          session_id: sessionId,
          recommend_break_after_minutes: 35,
          break_duration_minutes: 5,
        });
      } else if (action === "resume_conversation") {
        await api.respondAfterBreak({
          action: "resume_conversation",
          response_text: "Ready to resume calmly",
        });
      } else {
        await api.controlDesktopTimer({ action, duration_seconds: 300 });
      }
      await loadDesktopState();
    } catch (err) {
      setErrorMsg(err.message);
    }
  };

  if (!services?.desktop?.available) {
    return (
      <div className="rounded-2xl border border-amber-500/30 bg-[#0b1628]/90 p-6">
        <div className="flex items-center gap-3 text-amber-200">
          <AlertTriangle className="h-5 w-5" />
          <h2 className="text-base font-semibold">Desktop Agent Offline (Port 8001 / 8000)</h2>
        </div>
        <p className="mt-2 text-sm text-slate-300">
          Desktop automation proposals, Calm Workspace, Night Wind-Down, and session timers
          require Bhanu’s Desktop Agent (`127.0.0.1:8001` or unified `127.0.0.1:8000`). AURA never
          fabricates desktop execution when the backend is unavailable.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-5">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Monitor className="h-5 w-5 text-teal-300" />
            Permission-Based Desktop Companion
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Every desktop action uses a single-use 120s approval token. Nothing executes without your confirmation.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadDesktopState}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-teal-400/50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
          <button
            type="button"
            onClick={handleEmergencyStop}
            className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-500"
          >
            <OctagonAlert className="h-3.5 w-3.5" /> Emergency Stop
          </button>
        </div>
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {errorMsg}
        </div>
      ) : null}

      {/* Pending Proposal Approval Gate */}
      {pendingProposal ? (
        <div className="rounded-2xl border border-teal-400/50 bg-teal-950/35 p-5 shadow-lg">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="rounded-full bg-teal-500/20 px-3 py-0.5 text-xs font-semibold text-teal-200">
              Approval Required ({pendingProposal.risk_level} risk • {pendingProposal.expires_in_seconds}s TTL)
            </span>
            <span className="font-mono text-[11px] text-slate-400">{pendingProposal.proposal_id}</span>
          </div>
          <p className="mt-3 text-sm font-medium text-white">{pendingProposal.human_summary}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => handleDecision(true)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-teal-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-teal-400"
            >
              <ShieldCheck className="h-4 w-4" /> Approve & Execute
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handleDecision(false)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
            >
              <ShieldX className="h-4 w-4" /> Reject Action
            </button>
          </div>
        </div>
      ) : null}

      {actionResult ? (
        <div className="rounded-xl border border-slate-700 bg-slate-900/70 p-4 text-xs text-slate-200">
          <div className="font-semibold text-teal-200">
            Desktop Result: {actionResult.status}
          </div>
          <p className="mt-1 text-slate-300">{actionResult.human_summary || actionResult.message}</p>
        </div>
      ) : null}

      <div className="grid gap-4 md:grid-cols-3">
        {/* Calm Workspace Card */}
        <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-teal-100">
            <Sparkles className="h-4 w-4 text-teal-300" />
            Calm Workspace Mode
          </div>
          <p className="mt-2 text-xs text-slate-300">
            {calmData
              ? `Distracting windows detected: ${calmData.distracting_count ?? 0}. Unsaved work is preserved.`
              : "Loading workspace scan..."}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => proposeAction("calm_minimize", "", "Minimize distracting windows safely")}
              className="rounded-lg bg-teal-500/20 px-3 py-1.5 text-xs font-medium text-teal-200 hover:bg-teal-500/30"
            >
              Propose Calm Minimize
            </button>
            <button
              type="button"
              onClick={() => proposeAction("calm_restore", "", "Restore previously minimized windows")}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
            >
              Propose Restore
            </button>
          </div>
        </div>

        {/* Night Wind-Down Card */}
        <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-teal-100">
            <Moon className="h-4 w-4 text-indigo-300" />
            Night Wind-Down & Bedtime
          </div>
          <p className="mt-2 text-xs text-slate-300">
            {winddownData
              ? `Night window: ${winddownData.is_night_time ? "Active" : "Daytime"} • Brightness control: ${winddownData.brightness_supported ? "Supported" : "Not available"}`
              : "Checking local night status..."}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() =>
                proposeAction("night_winddown", "", "Apply gentle Night Wind-Down", {
                  target_brightness: 30,
                  minimize_distractions: true,
                })
              }
              className="rounded-lg bg-indigo-500/20 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-500/30"
            >
              Propose Wind-Down
            </button>
            <button
              type="button"
              onClick={() => proposeAction("revert_night_winddown", "", "Revert Night Wind-Down")}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
            >
              Revert
            </button>
          </div>
        </div>

        {/* Session Focus & Break Timer */}
        <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-teal-100">
            <Clock className="h-4 w-4 text-cyan-300" />
            Session Break Timer
          </div>
          <p className="mt-2 text-xs text-slate-300">
            {timerData
              ? `Break recommended: ${timerData.break_recommended ? "Yes" : "No"} • Paused: ${timerData.conversation_paused ? "Yes" : "No"}`
              : "Loading focus timer..."}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => handleTimerAction("start_session")}
              className="rounded-lg bg-cyan-500/20 px-2.5 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/30"
            >
              Start Focus
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("start_break")}
              className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
            >
              5m Break
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("pause")}
              className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
            >
              Pause
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("cancel")}
              className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("resume_conversation")}
              className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
            >
              Resume
            </button>
          </div>
        </div>
      </div>

      {/* Cognitive Offloading (15-min Chunks, Read-Only Originals) */}
      <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 text-sm font-semibold text-teal-100">
              <BookOpen className="h-4 w-4 text-teal-300" />
              Cognitive Offloading (15-Minute Chunks)
            </div>
            <p className="mt-1 text-xs text-slate-300">
              Inspects an approved folder read-only and creates non-destructive 15-minute study notes &amp; schedules in your workspace.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Approved folder for cognitive offloading"
              value={offloadFolder}
              onChange={(e) => setOffloadFolder(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
            >
              <option value="documents">Documents</option>
              <option value="desktop">Desktop</option>
              <option value="downloads">Downloads</option>
              <option value="workspace">AURA Workspace</option>
            </select>
            <button
              type="button"
              onClick={() =>
                proposeAction(
                  "cognitive_offload",
                  offloadFolder,
                  `Inspect '${offloadFolder}' read-only and create a 15-minute study plan`
                )
              }
              className="rounded-lg bg-teal-500/20 px-3 py-1.5 text-xs font-medium text-teal-200 hover:bg-teal-500/30"
            >
              Propose Cognitive Offload
            </button>
          </div>
        </div>
      </div>

      {/* Quick Safe Proposal Buttons */}
      <div className="rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs text-slate-300">
            Active Foreground Window:{" "}
            <span className="font-medium text-white">
              {statusData?.active_window?.title || statusData?.system?.platform || "Connected"}
            </span>
          </div>
          <button
            type="button"
            onClick={() => proposeAction("open_app", "notepad", "Open Notepad for private reflection")}
            className="rounded-lg border border-teal-500/30 bg-teal-500/10 px-3 py-1.5 text-xs font-medium text-teal-200 hover:bg-teal-500/20"
          >
            Propose Opening Notepad
          </button>
        </div>
      </div>
    </div>
  );
}
