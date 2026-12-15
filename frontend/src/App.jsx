import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Sparkles,
  MessageCircleHeart,
  Building2,
  HeartPulse,
  FileText,
  Monitor,
  EyeOff,
  PhoneCall,
  Settings,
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

const TABS = [
  { id: "sanctuary", label: "Sanctuary", icon: MessageCircleHeart },
  { id: "care", label: "Care & Booking", icon: Building2 },
  { id: "safebridge", label: "SafeBridge", icon: HeartPulse },
  { id: "handoff", label: "Clinical Handoff", icon: FileText },
  { id: "desktop", label: "Desktop Companion", icon: Monitor },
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
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_top,_rgba(20,184,166,0.12),_#060d18_60%)] text-slate-100">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-teal-500/15 bg-[#060d18]/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-teal-400 to-cyan-600 text-slate-950 shadow-md shadow-teal-500/20">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">AURA</h1>
              <p className="text-[11px] text-teal-200/75">
                Adaptive Understanding &amp; Responsive Assistant
              </p>
            </div>
          </div>

          <nav className="flex flex-wrap items-center gap-1.5" aria-label="Primary navigation">
            {TABS.map((tab) => {
              const Icon = tab.icon;
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
                    active
                      ? "bg-teal-500/20 text-teal-100 border border-teal-400/40"
                      : "text-slate-300 hover:bg-slate-800/70 hover:text-white border border-transparent"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {tab.label}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCloaked(true)}
              title="Quick-Cloak to Study Planner (Ctrl+Shift+H)"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-teal-400/40"
            >
              <EyeOff className="h-3.5 w-3.5 text-teal-300" />
              Quick Cloak
            </button>

            <button
              type="button"
              onClick={() => openEscalation([], "24/7 confidential human support is always available.")}
              className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/20 border border-rose-400/40 px-3 py-1.5 text-xs font-semibold text-rose-100 hover:bg-rose-500/30"
            >
              <PhoneCall className="h-3.5 w-3.5" />
              14416 / 112
            </button>

            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              aria-label="Open settings and privacy controls"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900/80 px-2.5 py-1.5 text-xs text-slate-200 hover:border-teal-400/40"
            >
              <Settings className="h-3.5 w-3.5 text-teal-300" />
              <span className="hidden sm:inline">{onlineCount}/3 Online</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl px-4 py-6">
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
