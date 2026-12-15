import React, { useCallback, useEffect, useMemo, useState } from "react";
import { MotionConfig } from "framer-motion";
import {
  Leaf,
  EyeOff,
  PhoneCall,
  Settings,
  Menu,
  X,
} from "lucide-react";
import { loadEndpointsConfig, saveEndpointsConfig } from "./config/apiConfig";
import { createAuraApi, discoverServices } from "./services/apiClient";
import { stopAllVoiceAudio } from "./services/speechService";
import { useAuraSession } from "./hooks/useAuraSession";
import HomePage from "./components/HomePage";
import SanctuaryChat from "./components/SanctuaryChat";
import CareAndBookingPanel from "./components/CareAndBookingPanel";
import SafeBridgePanel from "./components/SafeBridgePanel";
import ResourcesPage from "./components/ResourcesPage";
import PersistentVoiceDock from "./components/PersistentVoiceDock";
import DesktopActionsPanel from "./components/DesktopActionsPanel";
import HandoffPanel from "./components/HandoffPanel";
import EscalationModal from "./components/EscalationModal";
import StudyPlannerCloak from "./components/StudyPlannerCloak";
import SettingsPrivacyModal from "./components/SettingsPrivacyModal";
import { useAuraAgent } from "./hooks/useAuraAgent";

const PAGES = [
  { id: "home", label: "Home" },
  { id: "talk", label: "Talk to AURA" },
  { id: "care", label: "Care & Booking" },
  { id: "safebridge", label: "SafeBridge" },
  { id: "resources", label: "Mental Wellbeing Resources" },
  { id: "desktop", label: "Desktop Companion" },
  { id: "handoff", label: "Clinical Handoff" },
];

export default function App() {
  const [activeTab, setActiveTab] = useState("home");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [cloaked, setCloaked] = useState(false);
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

  const activateCloak = useCallback((shouldCloak) => {
    if (shouldCloak) {
      stopAllVoiceAudio();
    }
    setCloaked(shouldCloak);
  }, []);

  // Quick-cloak keyboard shortcut: Ctrl+Shift+H (always halts mic/audio cleanly)
  useEffect(() => {
    const onKey = (e) => {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "h") {
        e.preventDefault();
        setCloaked((prev) => {
          const next = !prev;
          if (next) stopAllVoiceAudio();
          return next;
        });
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

  const agent = useAuraAgent({
    api,
    services,
    activeSession,
    onAppendMessage: appendMessage,
    onSetLanguage: setLanguage,
    onNavigate: (tabId) => navigate(tabId),
    onActivateCloak: activateCloak,
    onOpenEscalation: openEscalation,
    onPlanSelected: setActivePlanId,
    cloaked,
  });

  if (cloaked) {
    return <StudyPlannerCloak onExitCloak={() => activateCloak(false)} />;
  }

  const onlineCount = [services?.desktop?.available, services?.ai?.available, services?.healthcare?.available].filter(Boolean).length;

  const navigate = (tabId) => {
    setActiveTab(tabId);
    setMobileMenuOpen(false);
  };

  return (
    <MotionConfig reducedMotion="user">
      <div className="flex min-h-screen flex-col bg-[#FFFFF0] text-[#1F2923]">
        {/* Light Warm Healthcare Top Bar */}
        <header className="sticky top-0 z-30 border-b border-[#E5E3D8] bg-[#FFFFF0]/95 backdrop-blur-xs">
          <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <button
              type="button"
              onClick={() => navigate("home")}
              className="flex items-center gap-2.5 text-left cursor-pointer"
            >
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#1F4D36] text-white">
                <Leaf className="h-5 w-5" />
              </div>
              <div>
                <div className="text-base font-bold tracking-tight text-[#1F2923]">AURA</div>
                <p className="text-[10px] font-medium text-[#525E57]">
                  Mental Healthcare Companion
                </p>
              </div>
            </button>

            <nav className="hidden items-center gap-1 xl:flex" aria-label="Primary navigation">
              {PAGES.map((page) => {
                const active = activeTab === page.id;
                return (
                  <button
                    key={page.id}
                    type="button"
                    onClick={() => navigate(page.id)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition cursor-pointer ${
                      active
                        ? "bg-[#E9F0EA] font-semibold text-[#1F4D36]"
                        : "text-[#4B5850] hover:bg-[#FAF8F2] hover:text-[#1F2923]"
                    }`}
                  >
                    {page.label}
                  </button>
                );
              })}
            </nav>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => activateCloak(true)}
                title="Quick-Cloak to Study Planner (Ctrl+Shift+H)"
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#D5D3C7] bg-white px-2.5 py-1.5 text-xs font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
              >
                <EyeOff className="h-3.5 w-3.5 text-[#1F4D36]" />
                <span className="hidden sm:inline">Quick Cloak</span>
              </button>

              <button
                type="button"
                onClick={() => openEscalation([], "24/7 confidential human support is always available.")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-[#9F1239] hover:bg-rose-100 cursor-pointer"
              >
                <PhoneCall className="h-3.5 w-3.5" />
                <span>14416 / 112</span>
              </button>

              <button
                type="button"
                onClick={() => navigate("settings")}
                aria-label="Open settings and privacy controls"
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer ${
                  activeTab === "settings"
                    ? "border-[#1F4D36] bg-[#E9F0EA] text-[#1F4D36]"
                    : "border-[#D5D3C7] bg-white text-[#4B5850] hover:bg-[#FAF8F2]"
                }`}
              >
                <Settings className="h-3.5 w-3.5 text-[#1F4D36]" />
                <span className="hidden md:inline">{onlineCount}/3 Online</span>
              </button>

              <button
                type="button"
                onClick={() => setMobileMenuOpen((v) => !v)}
                aria-label="Toggle mobile navigation"
                className="inline-flex items-center rounded-lg border border-[#D5D3C7] bg-white p-1.5 text-[#1F2923] xl:hidden cursor-pointer"
              >
                {mobileMenuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Mobile / Compact Nav Bar */}
          {mobileMenuOpen ? (
            <div className="border-t border-[#E5E3D8] bg-[#FAF8F2] px-4 py-3 xl:hidden">
              <div className="flex flex-wrap gap-1.5">
                {PAGES.map((page) => {
                  const active = activeTab === page.id;
                  return (
                    <button
                      key={page.id}
                      type="button"
                      onClick={() => navigate(page.id)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer ${
                        active ? "bg-[#1F4D36] text-white" : "border border-[#E5E3D8] bg-white text-[#1F2923]"
                      }`}
                    >
                      {page.label}
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={() => navigate("settings")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer ${
                    activeTab === "settings" ? "bg-[#1F4D36] text-white" : "border border-[#E5E3D8] bg-white text-[#1F2923]"
                  }`}
                >
                  Settings &amp; Privacy
                </button>
              </div>
            </div>
          ) : null}
        </header>

        {/* Main Active Page */}
        <main className={`flex-1 ${activeTab !== "talk" ? "pb-28" : ""}`}>
          {activeTab === "home" ? (
            <HomePage onNavigate={navigate} onOpenEscalation={openEscalation} />
          ) : null}

          {activeTab === "talk" ? (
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
              onNavigateTab={navigate}
              onPlanSelected={setActivePlanId}
              onAgentResponse={agent.executeStructuredActions}
              actionBanner={agent.actionBanner}
              pendingConfirmation={agent.pendingConfirmation}
            />
          ) : null}

          {activeTab === "care" ? (
            <CareAndBookingPanel
              api={api}
              services={services}
              sessionId={activeSession.sessionId}
              patientAlias={activeSession.patientAlias}
              language={activeSession.language}
              agentState={agent.agentCareState}
              pendingConfirmation={agent.pendingConfirmation}
              onAskAura={agent.submitMessage}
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
              agentState={agent.agentCareState}
              onPlanSelected={setActivePlanId}
              onOpenEscalation={openEscalation}
            />
          ) : null}

          {activeTab === "resources" ? (
            <ResourcesPage
              onNavigate={navigate}
              onOpenEscalation={openEscalation}
              focusTopic={agent.agentCareState.resourceTopic}
            />
          ) : null}

          {activeTab === "desktop" ? (
            <DesktopActionsPanel api={api} services={services} sessionId={activeSession.sessionId} />
          ) : null}

          {activeTab === "handoff" ? (
            <HandoffPanel
              api={api}
              services={services}
              sessionId={activeSession.sessionId}
              patientAlias={activeSession.patientAlias}
              agentState={agent.agentCareState}
            />
          ) : null}

          {activeTab === "settings" ? (
            <SettingsPrivacyModal
              isPage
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
              onBack={() => navigate("talk")}
            />
          ) : null}
        </main>

        {/* Grounded Healthcare Footer */}
        <footer className="border-t border-[#E5E3D8] bg-[#FAF8F2] py-6 text-xs text-[#525E57]">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 sm:px-6">
            <div className="max-w-2xl">
              <strong className="text-[#1F2923]">AURA — Adaptive Understanding &amp; Responsive Assistant</strong>
              <p className="mt-1">
                AURA supports patients and does not diagnose medical conditions or replace licensed
                mental healthcare professionals. Hospital directories and appointments shown are simulated prototype data.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 font-medium">
              <button type="button" onClick={() => navigate("resources")} className="text-[#1F4D36] hover:underline cursor-pointer">
                Wellbeing Resources
              </button>
              <button type="button" onClick={() => navigate("settings")} className="text-[#1F4D36] hover:underline cursor-pointer">
                Settings &amp; Privacy
              </button>
              <span className="font-semibold text-[#9F1239]">Tele-MANAS: 14416 • Emergency: 112</span>
            </div>
          </div>
        </footer>

        <EscalationModal
          open={escalationState.open}
          onClose={() => setEscalationState((s) => ({ ...s, open: false }))}
          resources={escalationState.resources}
          reason={escalationState.reason}
        />

        {activeTab !== "talk" ? (
          <PersistentVoiceDock
            activeTab={activeTab}
            agent={agent}
            language={activeSession.language}
            onOpenTalk={() => navigate("talk")}
          />
        ) : null}
      </div>
    </MotionConfig>
  );
}
