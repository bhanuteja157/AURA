import { isSameOriginUnified, loadEndpointsConfig } from "../config/apiConfig";

export class AuraApiError extends Error {
  constructor(message, { status = 0, code = "NETWORK_ERROR", details = {}, service = "unknown", offline = false } = {}) {
    super(message);
    this.name = "AuraApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.service = service;
    this.offline = offline;
  }
}

function getEffectiveUnifiedBase(cfg) {
  return isSameOriginUnified() ? "" : cfg.unifiedUrl;
}

async function probeJson(url, timeoutMs = 1500) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { signal: controller.signal });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Probes Unified (8000) and standalone services (8001, 8002, 8003) and resolves
 * live route bases without fabricating unavailable services.
 */
export async function discoverServices(customConfig = null) {
  const cfg = customConfig || loadEndpointsConfig();
  const unifiedBase = getEffectiveUnifiedBase(cfg);

  const unifiedModules =
    cfg.routingMode === "standalone"
      ? null
      : await probeJson(`${unifiedBase}/api/system/modules`);

  const unifiedUp = Boolean(unifiedModules && unifiedModules.service === "aura_unified");
  const modStatus = unifiedModules?.modules || {};

  // Avoid noisy ERR_CONNECTION_REFUSED probes against dead 8001/8002/8003 ports when unified :8000 is active.
  let desktopHealth = null;
  let aiHealth = null;
  let healthcareHealth = null;

  if (unifiedUp && cfg.routingMode !== "standalone") {
    if (modStatus.ai_engine?.available) {
      aiHealth = await probeJson(`${unifiedBase}/api/ai/health`);
    }
  } else {
    [desktopHealth, aiHealth, healthcareHealth] = await Promise.all([
      probeJson(`${cfg.desktopUrl}/health`),
      probeJson(`${cfg.aiUrl}/health`),
      probeJson(`${cfg.healthcareUrl}/health`),
    ]);
  }

  const resolveDesktop = () => {
    if ((cfg.routingMode === "unified" || cfg.routingMode === "auto") && unifiedUp && modStatus.desktop_agent?.available) {
      return { base: unifiedBase, available: true, mode: "unified:8000" };
    }
    if (desktopHealth?.status === "ok") {
      return { base: cfg.desktopUrl, available: true, mode: "standalone:8001" };
    }
    return { base: cfg.desktopUrl, available: false, mode: "offline" };
  };

  const resolveAi = () => {
    if ((cfg.routingMode === "unified" || cfg.routingMode === "auto") && unifiedUp && modStatus.ai_engine?.available) {
      return {
        base: `${unifiedBase}/api/ai`,
        available: true,
        mode: "unified:8000",
        geminiConfigured: Boolean(aiHealth?.gemini_configured),
        openaiConfigured: Boolean(aiHealth?.openai_configured),
        model: aiHealth?.model || "gemini-4-hydrogen",
        openaiModel: aiHealth?.openai_model || "gpt-4o-mini",
      };
    }
    if (aiHealth && (aiHealth.status === "ok" || aiHealth.service === "ai_engine")) {
      return {
        base: cfg.aiUrl,
        available: true,
        mode: "standalone:8002",
        geminiConfigured: Boolean(aiHealth?.gemini_configured),
        openaiConfigured: Boolean(aiHealth?.openai_configured),
        model: aiHealth?.model || "gemini-4-hydrogen",
        openaiModel: aiHealth?.openai_model || "gpt-4o-mini",
      };
    }
    return {
      base: cfg.aiUrl,
      available: false,
      mode: "offline",
      geminiConfigured: false,
      openaiConfigured: false,
      model: null,
      openaiModel: null,
    };
  };

  const resolveHealthcare = () => {
    if ((cfg.routingMode === "unified" || cfg.routingMode === "auto") && unifiedUp && modStatus.healthcare?.available) {
      const prefix = modStatus.healthcare?.mounted_prefix === "/api/healthcare" ? "/api/healthcare" : "";
      return { base: `${unifiedBase}${prefix}`, available: true, mode: "unified:8000" };
    }
    if (healthcareHealth?.status === "ok") {
      return { base: cfg.healthcareUrl, available: true, mode: "standalone:8003" };
    }
    return { base: cfg.healthcareUrl, available: false, mode: "offline" };
  };

  return {
    unified: { available: unifiedUp, base: unifiedBase || "http://127.0.0.1:8000", info: unifiedModules },
    desktop: resolveDesktop(),
    ai: resolveAi(),
    healthcare: resolveHealthcare(),
    checkedAt: new Date().toISOString(),
  };
}

async function requestJson(baseUrl, path, { method = "GET", body = null, headers = {}, service = "api" } = {}) {
  const url = `${baseUrl}${path}`;
  const reqHeaders = { ...headers };
  if (body !== null && !reqHeaders["Content-Type"]) {
    reqHeaders["Content-Type"] = "application/json";
  }

  let res;
  try {
    res = await fetch(url, {
      method,
      headers: reqHeaders,
      body: body !== null ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new AuraApiError(
      `Unable to reach ${service} at ${baseUrl || "same-origin"}. Ensure the backend server is running.`,
      { status: 0, code: "SERVICE_UNAVAILABLE", service, offline: true }
    );
  }

  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const payload = isJson ? await res.json().catch(() => null) : await res.text().catch(() => "");

  if (!res.ok) {
    const errObj = payload && typeof payload === "object" && payload.error ? payload.error : null;
    throw new AuraApiError(
      errObj?.message || (typeof payload === "string" && payload) || `Request failed with HTTP ${res.status}`,
      {
        status: res.status,
        code: errObj?.code || `HTTP_${res.status}`,
        details: errObj?.details || {},
        service,
        offline: false,
      }
    );
  }
  return payload;
}

export function createAuraApi(endpointsState) {
  const hcBase = endpointsState?.healthcare?.base ?? loadEndpointsConfig().healthcareUrl;
  const dtBase = endpointsState?.desktop?.base ?? loadEndpointsConfig().unifiedUrl;
  const aiBase = endpointsState?.ai?.base ?? loadEndpointsConfig().aiUrl;

  const aiPath = (sub) => (aiBase.endsWith("/api/ai") ? sub : `/ai${sub}`);

  return {
    // --- AI Engine (8002 or /api/ai on 8000) ---
    async sendAiMessage({ sessionId, userText, language, context = {} }) {
      return requestJson(aiBase, aiPath("/respond"), {
        method: "POST",
        body: { session_id: sessionId, user_text: userText, language, context },
        service: "ai_engine (8000)",
      });
    },

    getAiSession(sessionId) {
      return requestJson(aiBase, aiPath(`/session/${encodeURIComponent(sessionId)}`), {
        service: "ai_engine (8000)",
      });
    },

    verifyGemini() {
      return requestJson(aiBase, aiPath("/providers/verify"), {
        service: "ai_engine (8000)",
      });
    },

    setCloudConsent({ sessionId, cloudAiConsent }) {
      return requestJson(aiBase, aiPath("/consent"), {
        method: "POST",
        body: { session_id: sessionId, cloud_ai_consent: Boolean(cloudAiConsent) },
        service: "ai_engine (8000)",
      });
    },

    synthesizeSpeech({ sessionId, text, language = "en", cloudConsent = null, voice = "Kore" }) {
      return requestJson(aiBase, aiPath("/tts"), {
        method: "POST",
        body: {
          session_id: sessionId,
          text,
          language,
          cloud_consent: cloudConsent,
          voice,
        },
        service: "ai_engine (8000)",
      });
    },

    startScreening({ sessionId, instrument = "phq9", language = "en" }) {
      return requestJson(aiBase, aiPath("/screening/start"), {
        method: "POST",
        body: { session_id: sessionId, instrument, language },
        service: "ai_engine (8000)",
      });
    },

    answerScreening({ sessionId, answer, language = null }) {
      return requestJson(aiBase, aiPath("/screening/answer"), {
        method: "POST",
        body: { session_id: sessionId, answer, language },
        service: "ai_engine (8000)",
      });
    },

    getWaitMentoring({ sessionId, minutesWaiting = 5, userText = null, language = null, appointmentLabel = null }) {
      return requestJson(aiBase, aiPath("/mentoring/waiting"), {
        method: "POST",
        body: {
          session_id: sessionId,
          minutes_waiting: minutesWaiting,
          user_text: userText,
          language,
          appointment_label: appointmentLabel,
        },
        service: "ai_engine (8000)",
      });
    },

    requestAiReferral({ sessionId, consentToShareSummary = false, reason = "User requested care referral", language = null }) {
      return requestJson(aiBase, aiPath("/referral"), {
        method: "POST",
        body: {
          session_id: sessionId,
          consent_to_share_summary: consentToShareSummary,
          reason,
          language,
        },
        service: "ai_engine (8000)",
      });
    },

    // --- Healthcare & SafeBridge (8003 or /api/healthcare on 8000) ---
    getProviders(filters = {}) {
      const params = new URLSearchParams();
      Object.entries(filters).forEach(([k, v]) => {
        if (v !== "" && v !== null && v !== undefined) params.set(k, String(v));
      });
      const qs = params.toString();
      return requestJson(hcBase, `/api/providers${qs ? `?${qs}` : ""}`, { service: "healthcare (8003)" });
    },

    createAppointment(payload) {
      return requestJson(hcBase, "/api/appointments", {
        method: "POST",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    listAppointments(sessionId) {
      return requestJson(hcBase, `/api/appointments?session_id=${encodeURIComponent(sessionId)}`, {
        service: "healthcare (8003)",
      });
    },

    updateAppointment(appointmentId, payload) {
      return requestJson(hcBase, `/api/appointments/${encodeURIComponent(appointmentId)}`, {
        method: "PATCH",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    assessSafeBridge({ sessionId, text, riskScore = 0.0, language = "en", functionalDifficulty = null, difficultyTrend = null }) {
      const body = {
        session_id: sessionId,
        text,
        risk_score: riskScore,
        language,
      };
      if (functionalDifficulty !== null) body.functional_difficulty = functionalDifficulty;
      if (difficultyTrend !== null) body.difficulty_trend = difficultyTrend;
      return requestJson(hcBase, "/safebridge/assess", {
        method: "POST",
        body,
        service: "healthcare (8003)",
      });
    },

    createSafeBridgePlan(payload) {
      return requestJson(hcBase, "/api/safebridge/plan", {
        method: "POST",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    getSafeBridgePlan(planId) {
      return requestJson(hcBase, `/api/safebridge/plan/${encodeURIComponent(planId)}`, {
        service: "healthcare (8003)",
      });
    },

    adaptSafeBridgePlan(planId, payload) {
      return requestJson(hcBase, `/api/safebridge/plan/${encodeURIComponent(planId)}/adapt`, {
        method: "POST",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    getNextSafeBridgeActivity({ sessionId, currentDay = null, localTime = null, isSessionResume = false }) {
      const params = new URLSearchParams({ session_id: sessionId });
      if (currentDay) params.set("current_day", String(currentDay));
      if (localTime) params.set("local_time", localTime);
      if (isSessionResume) params.set("is_session_resume", "true");
      return requestJson(hcBase, `/api/safebridge/next?${params.toString()}`, {
        service: "healthcare (8003)",
      });
    },

    updateActivityState(activityId, payload) {
      return requestJson(hcBase, `/api/safebridge/activities/${encodeURIComponent(activityId)}/state`, {
        method: "PATCH",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    submitCheckin(payload) {
      return requestJson(hcBase, "/healthcare/checkin", {
        method: "POST",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    listCheckins(sessionId) {
      return requestJson(hcBase, `/healthcare/checkins?session_id=${encodeURIComponent(sessionId)}`, {
        service: "healthcare (8003)",
      });
    },

    getEscalationResources() {
      return requestJson(hcBase, "/api/escalation/resources", {
        service: "healthcare (8003)",
      });
    },

    previewHandoff(payload) {
      return requestJson(hcBase, "/api/handoff/preview", {
        method: "POST",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    updateHandoffPreview(draftId, payload) {
      return requestJson(hcBase, `/api/handoff/preview/${encodeURIComponent(draftId)}`, {
        method: "PATCH",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    generateHandoff(payload) {
      return requestJson(hcBase, "/api/handoff", {
        method: "POST",
        body: payload,
        service: "healthcare (8003)",
      });
    },

    getHandoffPdfUrl(downloadUrl) {
      if (downloadUrl.startsWith("http")) return downloadUrl;
      return `${hcBase}${downloadUrl}`;
    },

    // --- Desktop Agent (8001 or /api/desktop/* on 8000) ---
    getDesktopStatus() {
      return requestJson(dtBase, "/api/desktop/status", { service: "desktop_agent (8001/8000)" });
    },

    getDesktopActions() {
      return requestJson(dtBase, "/api/desktop/actions", { service: "desktop_agent (8001/8000)" });
    },

    proposeDesktopAction(payload) {
      return requestJson(dtBase, "/api/desktop/propose", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    confirmDesktopAction(payload) {
      return requestJson(dtBase, "/api/desktop/confirm", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    stopDesktopAutomation() {
      return requestJson(dtBase, "/api/desktop/stop", {
        method: "POST",
        service: "desktop_agent (8001/8000)",
      });
    },

    analyzeCalmWorkspace() {
      return requestJson(dtBase, "/api/desktop/calm/analyze", { service: "desktop_agent (8001/8000)" });
    },

    checkNightWinddown() {
      return requestJson(dtBase, "/api/desktop/winddown/check", { service: "desktop_agent (8001/8000)" });
    },

    getDesktopSessionTimer() {
      return requestJson(dtBase, "/api/desktop/session", { service: "desktop_agent (8001/8000)" });
    },

    startDesktopSession(payload) {
      return requestJson(dtBase, "/api/desktop/session/start", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    controlDesktopTimer(payload) {
      return requestJson(dtBase, "/api/desktop/session/timer", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    respondAfterBreak(payload) {
      return requestJson(dtBase, "/api/desktop/session/respond", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    listDesktopTasks() {
      return requestJson(dtBase, "/api/desktop/tasks", { service: "desktop_agent (8001/8000)" });
    },

    respondDesktopTask(taskId, payload) {
      return requestJson(dtBase, `/api/desktop/tasks/${encodeURIComponent(taskId)}/respond`, {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    getDesktopEvents(limit = 15) {
      return requestJson(dtBase, `/api/desktop/events?limit=${limit}`, { service: "desktop_agent (8001/8000)" });
    },

    escalateDesktopSafeBridge(payload) {
      return requestJson(dtBase, "/api/desktop/safebridge/escalate", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    // --- Agentic Intelligence, Avatar Events, Routines, Memory & Extended Desktop (Tarun integration) ---
    getModelStatus() {
      return requestJson(aiBase, aiPath("/models"), { service: "ai_engine (8000)" });
    },

    planAgentTask({ sessionId, command, language = null, approvedFolder = null }) {
      return requestJson(dtBase, "/api/agent/plan", {
        method: "POST",
        body: {
          session_id: sessionId,
          command,
          language,
          approved_folder: approvedFolder,
        },
        service: "agent_planner (8000)",
      });
    },

    approveAgentPlan({ planId, sessionId, approvalToken }) {
      return requestJson(dtBase, "/api/agent/approve", {
        method: "POST",
        body: { plan_id: planId, session_id: sessionId, approval_token: approvalToken },
        service: "agent_planner (8000)",
      });
    },

    rejectAgentPlan({ planId, sessionId, approvalToken = null, reason = null }) {
      return requestJson(dtBase, "/api/agent/reject", {
        method: "POST",
        body: { plan_id: planId, session_id: sessionId, approval_token: approvalToken, reason },
        service: "agent_planner (8000)",
      });
    },

    pauseAgentPlan({ planId, sessionId, approvalToken = null, reason = null }) {
      return requestJson(dtBase, "/api/agent/pause", {
        method: "POST",
        body: { plan_id: planId, session_id: sessionId, approval_token: approvalToken, reason },
        service: "agent_planner (8000)",
      });
    },

    resumeAgentPlan({ planId, sessionId, approvalToken = null }) {
      return requestJson(dtBase, "/api/agent/resume", {
        method: "POST",
        body: { plan_id: planId, session_id: sessionId, approval_token: approvalToken },
        service: "agent_planner (8000)",
      });
    },

    cancelAgentPlan({ planId, sessionId, approvalToken = null, reason = null }) {
      return requestJson(dtBase, "/api/agent/cancel", {
        method: "POST",
        body: { plan_id: planId, session_id: sessionId, approval_token: approvalToken, reason },
        service: "agent_planner (8000)",
      });
    },

    stopAgentAll(sessionId = null) {
      const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
      return requestJson(dtBase, `/api/agent/stop${qs}`, {
        method: "POST",
        service: "agent_planner (8000)",
      });
    },

    getAgentActivity(sessionId) {
      const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
      return requestJson(dtBase, `/api/agent/activity${qs}`, { service: "agent_planner (8000)" });
    },

    getAvatarState(sessionId) {
      const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
      return requestJson(dtBase, `/api/avatar/state${qs}`, { service: "avatar_events (8000)" });
    },

    publishAvatarState({ sessionId, state, statusMessage = "", progressPercent = 0, taskId = null }) {
      return requestJson(dtBase, "/api/avatar/state", {
        method: "POST",
        body: {
          session_id: sessionId,
          state,
          status_message: statusMessage,
          progress_percent: progressPercent,
          task_id: taskId,
        },
        service: "avatar_events (8000)",
      });
    },

    getAvatarStreamUrl(sessionId) {
      return `${dtBase}/api/avatar/events/stream?session_id=${encodeURIComponent(sessionId || "default-session")}`;
    },

    getSystemTelemetry() {
      return requestJson(dtBase, "/api/desktop/system/telemetry", { service: "desktop_agent (8001/8000)" });
    },

    adjustSystemVolume(payload) {
      return requestJson(dtBase, "/api/desktop/system/volume", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    manageDesktopWindow(payload) {
      return requestJson(dtBase, "/api/desktop/system/window", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    analyzeScreen(payload) {
      return requestJson(dtBase, "/api/desktop/screen/analyze", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    searchDesktopFiles({ q = "", folder = null, extensions = null, recentHours = null, limit = 25 } = {}) {
      const qs = new URLSearchParams();
      if (q) qs.set("q", q);
      if (folder) qs.set("folder", folder);
      if (extensions) qs.set("extensions", extensions);
      if (recentHours) qs.set("recent_hours", String(recentHours));
      qs.set("limit", String(limit));
      return requestJson(dtBase, `/api/desktop/files/search?${qs.toString()}`, {
        service: "desktop_agent (8001/8000)",
      });
    },

    summarizeDesktopFile(payload) {
      return requestJson(dtBase, "/api/desktop/files/summarize", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    organizeDesktopFiles(payload) {
      return requestJson(dtBase, "/api/desktop/files/organize", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    getBrowserSearchUrl(query, provider = "wikipedia") {
      return requestJson(
        dtBase,
        `/api/desktop/browser/search-url?query=${encodeURIComponent(query)}&provider=${encodeURIComponent(provider)}`,
        { service: "desktop_agent (8001/8000)" }
      );
    },

    summarizeWebpage(payload) {
      return requestJson(dtBase, "/api/desktop/browser/summarize", {
        method: "POST",
        body: payload,
        service: "desktop_agent (8001/8000)",
      });
    },

    getAssistantMemory(profileId = "default") {
      return requestJson(dtBase, `/api/memory?profile_id=${encodeURIComponent(profileId)}`, {
        service: "assistant_memory (8000)",
      });
    },

    updateAssistantMemory(payload) {
      return requestJson(dtBase, "/api/memory", {
        method: "PUT",
        body: payload,
        service: "assistant_memory (8000)",
      });
    },

    deleteAssistantMemoryKey(key, profileId = "default") {
      return requestJson(
        dtBase,
        `/api/memory/${encodeURIComponent(key)}?profile_id=${encodeURIComponent(profileId)}`,
        { method: "DELETE", service: "assistant_memory (8000)" }
      );
    },

    clearAssistantMemory(profileId = "default") {
      return requestJson(dtBase, `/api/memory/clear?profile_id=${encodeURIComponent(profileId)}`, {
        method: "POST",
        service: "assistant_memory (8000)",
      });
    },

    getRoutines() {
      return requestJson(dtBase, "/api/routines", { service: "routines (8000)" });
    },

    saveRoutine(payload) {
      return requestJson(dtBase, "/api/routines", {
        method: "POST",
        body: payload,
        service: "routines (8000)",
      });
    },

    runRoutine(routineId, sessionId) {
      return requestJson(dtBase, `/api/routines/${encodeURIComponent(routineId)}/run`, {
        method: "POST",
        body: { session_id: sessionId },
        service: "routines (8000)",
      });
    },

    pauseRoutine(routineId) {
      return requestJson(dtBase, `/api/routines/${encodeURIComponent(routineId)}/pause`, {
        method: "POST",
        service: "routines (8000)",
      });
    },

    resumeRoutine(routineId) {
      return requestJson(dtBase, `/api/routines/${encodeURIComponent(routineId)}/resume`, {
        method: "POST",
        service: "routines (8000)",
      });
    },

    deleteRoutine(routineId) {
      return requestJson(dtBase, `/api/routines/${encodeURIComponent(routineId)}`, {
        method: "DELETE",
        service: "routines (8000)",
      });
    },
  };
}
