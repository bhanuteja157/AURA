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
  Cpu,
  FolderSearch,
  Database,
  Play,
  Eye,
} from "lucide-react";

export default function DesktopActionsPanel({ api, services, sessionId }) {
  const [statusData, setStatusData] = useState(null);
  const [calmData, setCalmData] = useState(null);
  const [winddownData, setWinddownData] = useState(null);
  const [timerData, setTimerData] = useState(null);
  const [telemetry, setTelemetry] = useState(null);
  const [routines, setRoutines] = useState({ presets: [], custom_routines: [], scheduler_running: false });
  const [agentActivity, setAgentActivity] = useState(null);
  const [agentCommand, setAgentCommand] = useState("");
  const [fileQuery, setFileQuery] = useState("");
  const [foundFiles, setFoundFiles] = useState([]);
  const [fileSummary, setFileSummary] = useState(null);
  const [screenAnalysis, setScreenAnalysis] = useState(null);
  const [assistantMemory, setAssistantMemory] = useState(null);
  const [memorySubjectInput, setMemorySubjectInput] = useState("");
  const [pendingProposal, setPendingProposal] = useState(null);
  const [actionResult, setActionResult] = useState(null);
  const [offloadFolder, setOffloadFolder] = useState("documents");
  const [errorMsg, setErrorMsg] = useState("");
  const [loading, setLoading] = useState(false);

  const loadDesktopState = useCallback(async () => {
    if (!services?.desktop?.available) return;
    setErrorMsg("");
    try {
      const [st, calm, wd, tm, tel, rt, act, mem] = await Promise.all([
        api.getDesktopStatus(),
        api.analyzeCalmWorkspace(),
        api.checkNightWinddown(),
        api.getDesktopSessionTimer(),
        api.getSystemTelemetry ? api.getSystemTelemetry().catch(() => null) : Promise.resolve(null),
        api.getRoutines ? api.getRoutines().catch(() => null) : Promise.resolve(null),
        api.getAgentActivity ? api.getAgentActivity(sessionId).catch(() => null) : Promise.resolve(null),
        api.getAssistantMemory ? api.getAssistantMemory("default").catch(() => null) : Promise.resolve(null),
      ]);
      setStatusData(st);
      setCalmData(calm);
      setWinddownData(wd);
      setTimerData(tm);
      if (tel) setTelemetry(tel);
      if (rt) setRoutines(rt);
      if (act?.active_plan) setAgentActivity(act.active_plan);
      if (mem) setAssistantMemory(mem);
    } catch (err) {
      setErrorMsg(err.message);
    }
  }, [api, services?.desktop?.available, sessionId]);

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
      if (api.stopAgentAll) {
        await api.stopAgentAll(sessionId).catch(() => null);
      }
      setPendingProposal(null);
      setActionResult(res);
      await loadDesktopState();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handlePlanAgent = async (commandText) => {
    const cmd = (commandText || agentCommand).trim();
    if (!cmd || !api.planAgentTask) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const plan = await api.planAgentTask({ sessionId, command: cmd });
      setAgentActivity(plan);
      setAgentCommand("");
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleAgentDecision = async (kind) => {
    if (!agentActivity) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const tok = agentActivity.pending_permissions?.approval_token || null;
      const args = { planId: agentActivity.plan_id, sessionId: agentActivity.session_id, approvalToken: tok };
      let updated = null;
      if (kind === "approve") updated = await api.approveAgentPlan(args);
      else if (kind === "reject") updated = await api.rejectAgentPlan({ ...args, reason: "Declined in Desktop Companion" });
      else if (kind === "pause") updated = await api.pauseAgentPlan(args);
      else if (kind === "resume") updated = await api.resumeAgentPlan(args);
      else if (kind === "cancel") updated = await api.cancelAgentPlan(args);
      if (updated) setAgentActivity(updated);
      await loadDesktopState();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleSearchFiles = async () => {
    if (!api.searchDesktopFiles) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.searchDesktopFiles({ q: fileQuery.trim() });
      setFoundFiles(res.files || []);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleSummarizeFile = async (filePath) => {
    if (!api.summarizeDesktopFile) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.summarizeDesktopFile({ file_path: filePath, create_revision_doc: true });
      setFileSummary(res);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleRunRoutine = async (routineId) => {
    if (!api.runRoutine) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.runRoutine(routineId, sessionId);
      if (res?.agent_plan) setAgentActivity(res.agent_plan);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleAnalyzeScreen = async () => {
    if (!api.analyzeScreen) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.analyzeScreen({ explicit_consent: true, capture_image: true, label: "desktop_panel_check" });
      setScreenAnalysis(res);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveMemorySubject = async () => {
    if (!memorySubjectInput.trim() || !api.updateAssistantMemory) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const existing = assistantMemory?.study_subjects || [];
      const nextSubjects = existing.includes(memorySubjectInput.trim())
        ? existing
        : [...existing, memorySubjectInput.trim()];
      const updated = await api.updateAssistantMemory({ profile_id: "default", study_subjects: nextSubjects });
      setAssistantMemory(updated);
      setMemorySubjectInput("");
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleClearMemory = async () => {
    if (!api.clearAssistantMemory) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const cleared = await api.clearAssistantMemory("default");
      setAssistantMemory(cleared);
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
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-6">
          <div className="flex items-center gap-3 text-amber-900">
            <AlertTriangle className="h-5 w-5" />
            <h2 className="text-base font-semibold">Desktop Agent Offline (Port 8001 / 8000)</h2>
          </div>
          <p className="mt-2 text-sm text-[#4B5850]">
            Desktop automation proposals, Calm Workspace, Night Wind-Down, and session timers require the
            Desktop Agent on `127.0.0.1:8000` (or standalone port `8001`). AURA never simulates execution
            without backend confirmation.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#E5E3D8] bg-white p-6">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-[#1F2923]">
            <Monitor className="h-6 w-6 text-[#1F4D36]" />
            Desktop Companion &amp; Study Pacing
          </h1>
          <p className="mt-1 text-xs text-[#525E57]">
            Every action requires an explicit single-use 120s approval token. Credentials and arbitrary shell commands are always blocked.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadDesktopState}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-xs font-medium text-[#1F2923] hover:bg-[#E9F0EA] cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
          <button
            type="button"
            onClick={handleEmergencyStop}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#9F1239] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#881337] cursor-pointer"
          >
            <OctagonAlert className="h-3.5 w-3.5" /> Emergency Stop
          </button>
        </div>
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs text-rose-800">{errorMsg}</div>
      ) : null}

      {pendingProposal ? (
        <div className="rounded-2xl border-2 border-[#1F4D36] bg-[#F2F6F2] p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="rounded-full bg-[#1F4D36] px-3 py-0.5 text-xs font-semibold text-white">
              Approval Required ({pendingProposal.risk_level} risk • {pendingProposal.expires_in_seconds}s TTL)
            </span>
            <span className="font-mono text-[11px] text-[#525E57]">{pendingProposal.proposal_id}</span>
          </div>
          <p className="mt-3 text-sm font-semibold text-[#1F2923]">{pendingProposal.human_summary}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => handleDecision(true)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#1F4D36] px-4 py-2 text-xs font-semibold text-white hover:bg-[#163827] cursor-pointer"
            >
              <ShieldCheck className="h-4 w-4" /> Approve &amp; Execute
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handleDecision(false)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-white px-4 py-2 text-xs font-semibold text-rose-800 hover:bg-rose-50 cursor-pointer"
            >
              <ShieldX className="h-4 w-4" /> Reject Action
            </button>
          </div>
        </div>
      ) : null}

      {actionResult ? (
        <div className="rounded-xl border border-[#A9C2AE] bg-[#F2F6F2] p-4 text-xs text-[#1F2923]">
          <div className="font-semibold text-[#1F4D36]">Desktop Result: {actionResult.status}</div>
          <p className="mt-1 text-[#4B5850]">{actionResult.human_summary || actionResult.message}</p>
        </div>
      ) : null}

      <div className="grid gap-4 md:grid-cols-3">
        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
            <Sparkles className="h-4 w-4 text-[#1F4D36]" />
            Calm Workspace Mode
          </div>
          <p className="mt-2 text-xs text-[#525E57]">
            {calmData
              ? `Distracting windows detected: ${calmData.distracting_count ?? 0}. Unsaved work is preserved.`
              : "Loading workspace scan..."}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => proposeAction("calm_minimize", "", "Minimize distracting windows safely")}
              className="rounded-lg bg-[#E9F0EA] px-3 py-1.5 text-xs font-semibold text-[#1F4D36] hover:bg-[#D6E5D8] cursor-pointer"
            >
              Propose Calm Minimize
            </button>
            <button
              type="button"
              onClick={() => proposeAction("calm_restore", "", "Restore previously minimized windows")}
              className="rounded-lg border border-[#D5D3C7] px-3 py-1.5 text-xs font-medium text-[#4B5850] hover:bg-[#FAF8F2] cursor-pointer"
            >
              Propose Restore
            </button>
          </div>
        </div>

        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
            <Moon className="h-4 w-4 text-[#1F4D36]" />
            Night Wind-Down &amp; Bedtime
          </div>
          <p className="mt-2 text-xs text-[#525E57]">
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
              className="rounded-lg bg-[#E9F0EA] px-3 py-1.5 text-xs font-semibold text-[#1F4D36] hover:bg-[#D6E5D8] cursor-pointer"
            >
              Propose Wind-Down
            </button>
            <button
              type="button"
              onClick={() => proposeAction("revert_night_winddown", "", "Revert Night Wind-Down")}
              className="rounded-lg border border-[#D5D3C7] px-3 py-1.5 text-xs font-medium text-[#4B5850] hover:bg-[#FAF8F2] cursor-pointer"
            >
              Revert
            </button>
          </div>
        </div>

        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
            <Clock className="h-4 w-4 text-[#1F4D36]" />
            Session Break Timer
          </div>
          <p className="mt-2 text-xs text-[#525E57]">
            {timerData
              ? `Break recommended: ${timerData.break_recommended ? "Yes" : "No"} • Paused: ${timerData.conversation_paused ? "Yes" : "No"}`
              : "Loading focus timer..."}
          </p>
          <div className="mt-4 flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => handleTimerAction("start_session")}
              className="rounded-lg bg-[#E9F0EA] px-2.5 py-1.5 text-xs font-semibold text-[#1F4D36] hover:bg-[#D6E5D8] cursor-pointer"
            >
              Start Focus
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("start_break")}
              className="rounded-lg border border-[#D5D3C7] px-2.5 py-1.5 text-xs font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
            >
              5m Break
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("pause")}
              className="rounded-lg border border-[#D5D3C7] px-2.5 py-1.5 text-xs font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
            >
              Pause
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("cancel")}
              className="rounded-lg border border-[#D5D3C7] px-2.5 py-1.5 text-xs font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => handleTimerAction("resume_conversation")}
              className="rounded-lg border border-[#D5D3C7] px-2.5 py-1.5 text-xs font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
            >
              Resume
            </button>
          </div>
        </div>
      </div>

      <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
              <BookOpen className="h-4 w-4 text-[#1F4D36]" />
              Cognitive Offloading (15-Minute Chunks)
            </div>
            <p className="mt-1 text-xs text-[#525E57]">
              Inspects a user-approved folder read-only and drafts calm 15-minute study schedules without changing originals.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Approved folder for cognitive offloading"
              value={offloadFolder}
              onChange={(e) => setOffloadFolder(e.target.value)}
              className="rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-2.5 py-1.5 text-xs text-[#1F2923]"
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
              className="rounded-lg bg-[#1F4D36] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#163827] cursor-pointer"
            >
              Propose Cognitive Offload
            </button>
          </div>
        </div>
      </div>

      <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs text-[#525E57]">
            Active Foreground Window:{" "}
            <span className="font-semibold text-[#1F2923]">
              {statusData?.active_window?.title || statusData?.system?.platform || "Connected"}
            </span>
          </div>
          <button
            type="button"
            onClick={() => proposeAction("open_app", "notepad", "Open Notepad for private reflection")}
            className="rounded-lg border border-[#D4DFD5] bg-[#F2F6F2] px-3 py-1.5 text-xs font-semibold text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
          >
            Propose Opening Notepad
          </button>
        </div>
      </div>

      {/* Live Agentic Plan Activity, Telemetry, Routines, Files & Assistant Memory */}
      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
              <Cpu className="h-4 w-4 text-[#1F4D36]" />
              Live Agent Plan &amp; Telemetry
            </h2>
            {telemetry ? (
              <span className="rounded-full bg-[#E9F0EA] px-2.5 py-0.5 text-[11px] font-medium text-[#1F4D36]">
                CPU {telemetry.cpu_percent}% • RAM {telemetry.memory?.percent}%
                {telemetry.battery?.available ? ` • Bat ${telemetry.battery.percent}%` : ""}
              </span>
            ) : null}
          </div>
          <div className="mt-3 flex gap-2">
            <input
              type="text"
              aria-label="Multi-step agent command"
              value={agentCommand}
              onChange={(e) => setAgentCommand(e.target.value)}
              placeholder="e.g., Create a Java revision schedule, find notes..."
              className="flex-1 rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-xs text-[#1F2923]"
            />
            <button
              type="button"
              disabled={loading || !agentCommand.trim()}
              onClick={() => handlePlanAgent()}
              className="rounded-xl bg-[#1F4D36] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#163827] disabled:opacity-50 cursor-pointer"
            >
              Plan Steps
            </button>
          </div>
          {agentActivity ? (
            <div className="mt-3 rounded-xl border border-[#D4DFD5] bg-[#FAF8F2] p-3 text-xs">
              <div className="flex items-center justify-between font-semibold text-[#1F2923]">
                <span>
                  {agentActivity.current_goal} ({agentActivity.status})
                </span>
                <span>{agentActivity.progress_percent || 0}%</span>
              </div>
              {Array.isArray(agentActivity.proposed_plan) && agentActivity.proposed_plan.length > 0 ? (
                <ul className="mt-1.5 list-disc list-inside space-y-0.5 text-[#525E57]">
                  {agentActivity.proposed_plan.map((s) => (
                    <li key={s.step_index}>{s.description}</li>
                  ))}
                </ul>
              ) : null}
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {agentActivity.status === "awaiting_approval" ? (
                  <>
                    <button
                      type="button"
                      onClick={() => handleAgentDecision("approve")}
                      className="rounded-lg bg-[#1F4D36] px-3 py-1 font-semibold text-white cursor-pointer"
                    >
                      Approve Plan
                    </button>
                    <button
                      type="button"
                      onClick={() => handleAgentDecision("reject")}
                      className="rounded-lg border border-rose-300 bg-white px-3 py-1 font-medium text-rose-800 cursor-pointer"
                    >
                      Reject
                    </button>
                  </>
                ) : null}
                {["awaiting_approval", "executing"].includes(agentActivity.status) ? (
                  <button
                    type="button"
                    onClick={() => handleAgentDecision("pause")}
                    className="rounded-lg border border-[#D5D3C7] bg-white px-2.5 py-1 text-[#1F2923] cursor-pointer"
                  >
                    Pause
                  </button>
                ) : null}
                {agentActivity.status === "paused" ? (
                  <button
                    type="button"
                    onClick={() => handleAgentDecision("resume")}
                    className="rounded-lg bg-[#1F4D36] px-2.5 py-1 text-white cursor-pointer"
                  >
                    Resume
                  </button>
                ) : null}
                {["awaiting_approval", "paused", "executing"].includes(agentActivity.status) ? (
                  <button
                    type="button"
                    onClick={() => handleAgentDecision("cancel")}
                    className="rounded-lg border border-[#D5D3C7] bg-white px-2.5 py-1 text-[#525E57] cursor-pointer"
                  >
                    Cancel
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>

        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
              <Play className="h-4 w-4 text-[#1F4D36]" />
              Personal Routines &amp; Screen Check
            </h2>
            <button
              type="button"
              disabled={loading}
              onClick={handleAnalyzeScreen}
              className="inline-flex items-center gap-1 rounded-lg border border-[#D4DFD5] bg-[#F2F6F2] px-2.5 py-1 text-[11px] font-semibold text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
            >
              <Eye className="h-3.5 w-3.5" /> Inspect Screen (Consent)
            </button>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {(routines?.presets || []).map((rtn) => (
              <button
                key={rtn.routine_id}
                type="button"
                disabled={loading}
                onClick={() => handleRunRoutine(rtn.preset_type || rtn.routine_id)}
                className="rounded-lg border border-[#DCE5DD] bg-[#FAF8F2] px-3 py-1.5 text-xs font-medium text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
              >
                Propose {rtn.name}
              </button>
            ))}
          </div>
          {screenAnalysis ? (
            <div className="mt-3 rounded-xl border border-[#DCE5DD] bg-[#FAF8F2] p-3 text-xs text-[#4B5850]">
              <div className="font-semibold text-[#1F2923]">
                Window: {screenAnalysis.active_window?.title || "Active Screen"} (Local Only)
              </div>
              {screenAnalysis.detected_errors?.length > 0 ? (
                <div className="mt-1 text-rose-800">{screenAnalysis.detected_errors[0].summary}</div>
              ) : (
                <div className="mt-1">No screen errors flagged.</div>
              )}
            </div>
          ) : null}
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
            <FolderSearch className="h-4 w-4 text-[#1F4D36]" />
            Approved Study File Assistant
          </h2>
          <div className="mt-3 flex gap-2">
            <input
              type="text"
              aria-label="Search approved files"
              value={fileQuery}
              onChange={(e) => setFileQuery(e.target.value)}
              placeholder="Search notes (e.g., Java, Thermodynamics)..."
              className="flex-1 rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-xs text-[#1F2923]"
            />
            <button
              type="button"
              disabled={loading}
              onClick={handleSearchFiles}
              className="rounded-xl bg-[#E9F0EA] px-3.5 py-2 text-xs font-semibold text-[#1F4D36] hover:bg-[#D6E5D8] cursor-pointer"
            >
              Search
            </button>
          </div>
          {foundFiles.length > 0 ? (
            <div className="mt-2.5 space-y-1.5 text-xs">
              {foundFiles.slice(0, 4).map((f) => (
                <div key={f.path} className="flex items-center justify-between gap-2 rounded-lg bg-[#FAF8F2] px-3 py-1.5">
                  <span className="truncate font-medium text-[#1F2923]">{f.name}</span>
                  <button
                    type="button"
                    onClick={() => handleSummarizeFile(f.path)}
                    className="shrink-0 font-semibold text-[#1F4D36] hover:underline cursor-pointer"
                  >
                    Summarize
                  </button>
                </div>
              ))}
            </div>
          ) : null}
          {fileSummary ? (
            <div className="mt-2.5 rounded-xl border border-[#DCE5DD] bg-[#F2F6F2] p-3 text-xs text-[#1F2923]">
              <div className="font-semibold">{fileSummary.filename} (Originals preserved)</div>
              <p className="mt-1 text-[#4B5850]">{fileSummary.summary}</p>
            </div>
          ) : null}
        </div>

        <div className="rounded-2xl border border-[#E5E3D8] bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[#1F2923]">
              <Database className="h-4 w-4 text-[#1F4D36]" />
              Assistant Memory (Local SQLite)
            </h2>
            <button
              type="button"
              onClick={handleClearMemory}
              className="text-xs font-medium text-rose-800 hover:underline cursor-pointer"
            >
              Clear Memory
            </button>
          </div>
          <p className="mt-1 text-[11px] text-[#525E57]">
            Stores only study subjects and workspace preferences separately from Healthcare records.
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {(assistantMemory?.study_subjects || []).map((sub) => (
              <span key={sub} className="rounded-full bg-[#E9F0EA] px-2.5 py-0.5 text-[11px] font-medium text-[#1F4D36]">
                {sub}
              </span>
            ))}
          </div>
          <div className="mt-3 flex gap-2">
            <input
              type="text"
              aria-label="Add study subject"
              value={memorySubjectInput}
              onChange={(e) => setMemorySubjectInput(e.target.value)}
              placeholder="Add subject (e.g., Java, OS)..."
              className="flex-1 rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-xs text-[#1F2923]"
            />
            <button
              type="button"
              onClick={handleSaveMemorySubject}
              className="rounded-xl border border-[#D4DFD5] bg-[#FAF8F2] px-3 py-2 text-xs font-semibold text-[#1F4D36] hover:bg-[#E9F0EA] cursor-pointer"
            >
              Save
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
