import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Sparkles,
  EyeOff,
  PhoneCall,
  Settings,
  ArrowLeft,
} from "lucide-react";
import { loadEndpointsConfig, saveEndpointsConfig } from "./config/apiConfig";
import { createAuraApi, discoverServices } from "./services/apiClient";
import { useAuraSession } from "./hooks/useAuraSession";
import SanctuaryChat from "./components/SanctuaryChat";
import CareAndBookingPanel from "./components/CareAndBookingPanel";
import SafeBridgePanel from "./components/SafeBridgePanel";
import HandoffPanel from "./components/HandoffPanel";
import DesktopActionsPanel from "./components/DesktopActionsPanel";
import EscalationModal from "./components/EscalationModal";
import StudyPlannerCloak from "./components/StudyPlannerCloak";
import SettingsPrivacyModal from "./components/SettingsPrivacyModal";

const VIEWS = [
  { id: "sanctuary", label: "Sanctuary" },
  { id: "care", label: "Care & Booking" },
  { id: "safebridge", label: "SafeBridge" },
  { id: "handoff", label: "Clinical Handoff" },
  { id: "desktop", label: "Desktop Companion" },
];

export default function App() {
  const [activeTab, setActiveTab] = useState("sanctuary");
  const [cloaked, setCloaked] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [escalationState, setEscalationState] = useState({
    open: false,
    resources: [],
    reason: "",
  });
  const [activePlanId, setActivePlanId] = useState(null);

  const [apiConfig, setApiConfig] = useState(loadEndpointsConfig);
  const [services, setServices] = useState(null);

  const {
    sessions,
    activeSession,
    setActiveSessionId,
    createNewSession,
    appendMessage,
    setLanguage,
    updateSessionMeta,
    deleteSession,
    wipeAllLocalData,
  } = useAuraSession();

  const refreshServices = useCallback(
    async (customCfg = null) => {
      const next = await discoverServices(customCfg || apiConfig);
      setServices(next);
      return next;
    },
    [apiConfig]
  );

  useEffect(() => {
    refreshServices();
  }, [refreshServices]);

  // Quick-cloak keyboard shortcut: Ctrl+Shift+H
  useEffect(() => {
    const onKey = (e) => {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "h") {
        e.preventDefault();
        setCloaked((c) => !c);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const api = useMemo(() => createAuraApi(services), [services]);

  const openEscalation = useCallback(
    async (resources = [], reason = "") => {
      let resolvedResources = resources;
      if ((!resolvedResources || resolvedResources.length === 0) && services?.healthcare?.available) {
        try {
          const res = await api.getEscalationResources();
          resolvedResources = res.resources || [];
        } catch {
          // fallback inside modal
        }
      }
      setEscalationState({ open: true, resources: resolvedResources, reason });
    },
    [api, services?.healthcare?.available]
  );

  if (cloaked) {
    return <StudyPlannerCloak onExitCloak={() => setCloaked(false)} />;
  }

  const onlineCount = [services?.desktop?.available, services?.ai?.available, services?.healthcare?.available].filter(Boolean).length;

  return (
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_top,_rgba(45,212,191,0.13),_#060d18_62%)] text-slate-100">
      {/* Minimal Sanctuary Top Bar */}
      <header className="sticky top-0 z-30 border-b border-white/5 bg-[#060d18]/75 backdrop-blur-xl">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-teal-300 to-cyan-600 text-slate-950 shadow-md shadow-teal-500/20">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-semibold tracking-tight text-white">AURA Sanctuary</h1>
              <p className="text-[10px] text-slate-400">
                Anonymous • No registration required
              </p>
            </div>
          </div>

          <nav
            className="flex flex-wrap items-center gap-1 rounded-full border border-white/5 bg-white/[0.03] p-1"
            aria-label="Primary navigation"
          >
            {VIEWS.map((view) => {
              const active = activeTab === view.id;
              return (
                <button
                  key={view.id}
                  type="button"
                  onClick={() => setActiveTab(view.id)}
                  className={`rounded-full px-3 py-1 text-[11px] font-medium transition ${
                    active
                      ? "bg-teal-400/20 text-teal-100"
                      : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                  }`}
                >
                  {view.label}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setCloaked(true)}
              title="Quick-Cloak to Study Planner (Ctrl+Shift+H)"
              className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-white/[0.03] px-2.5 py-1 text-[11px] font-medium text-slate-300 hover:border-teal-400/35 hover:text-white"
            >
              <EyeOff className="h-3 w-3 text-teal-300" />
              Quick Cloak
            </button>

            <button
              type="button"
              onClick={() => openEscalation([], "24/7 confidential human support is always available.")}
              className="inline-flex items-center gap-1 rounded-full border border-rose-400/35 bg-rose-500/15 px-2.5 py-1 text-[11px] font-semibold text-rose-100 hover:bg-rose-500/25"
            >
              <PhoneCall className="h-3 w-3" />
              14416 / 112
            </button>

            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              aria-label="Open settings and privacy controls"
              className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.03] px-2.5 py-1 text-[11px] text-slate-300 hover:border-teal-400/35 hover:text-white"
            >
              <Settings className="h-3 w-3 text-teal-300" />
              <span className="hidden sm:inline">{onlineCount}/3 Online</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Centered Canvas */}
      <main className="mx-auto max-w-5xl px-4 py-5">
        {activeTab !== "sanctuary" ? (
          <div className="mb-4">
            <button
              type="button"
              onClick={() => setActiveTab("sanctuary")}
              className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1.5 text-xs text-slate-300 hover:border-teal-400/40 hover:text-white"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Voice Sanctuary
            </button>
          </div>
        ) : null}

        {activeTab === "sanctuary" ? (
          <SanctuaryChat
            api={api}
            services={services}
            sessions={sessions}
            activeSession={activeSession}
            onSelectSession={setActiveSessionId}
            onNewSession={createNewSession}
            onDeleteSession={deleteSession}
            onAppendMessage={appendMessage}
            onSetLanguage={setLanguage}
            onUpdateAlias={(alias) => updateSessionMeta({ patientAlias: alias })}
            onOpenEscalation={openEscalation}
            onNavigateTab={setActiveTab}
            onPlanSelected={setActivePlanId}
          />
        ) : null}

        {activeTab === "care" ? (
          <CareAndBookingPanel
            api={api}
            services={services}
            sessionId={activeSession.sessionId}
            patientAlias={activeSession.patientAlias}
            language={activeSession.language}
            onOpenEscalation={openEscalation}
            onAppointmentCreated={(appt) => {
              if (appt?.safebridge_plan_id) setActivePlanId(appt.safebridge_plan_id);
            }}
          />
        ) : null}

        {activeTab === "safebridge" ? (
          <SafeBridgePanel
            api={api}
            services={services}
            sessionId={activeSession.sessionId}
            patientAlias={activeSession.patientAlias}
            language={activeSession.language}
            activePlanId={activePlanId}
            onPlanSelected={setActivePlanId}
            onOpenEscalation={openEscalation}
          />
        ) : null}

        {activeTab === "handoff" ? (
          <HandoffPanel
            api={api}
            services={services}
            sessionId={activeSession.sessionId}
            patientAlias={activeSession.patientAlias}
          />
        ) : null}

        {activeTab === "desktop" ? (
          <DesktopActionsPanel
            api={api}
            services={services}
            sessionId={activeSession.sessionId}
          />
        ) : null}
      </main>

      <EscalationModal
        open={escalationState.open}
        onClose={() => setEscalationState((s) => ({ ...s, open: false }))}
        resources={escalationState.resources}
        reason={escalationState.reason}
      />

      <SettingsPrivacyModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        config={apiConfig}
        services={services}
        onSaveConfig={(next) => {
          const saved = saveEndpointsConfig(next);
          setApiConfig(saved);
          return saved;
        }}
        onRefreshServices={refreshServices}
        onWipeAllData={() => {
          wipeAllLocalData();
          setActivePlanId(null);
        }}
      />
    </div>
  );
}
