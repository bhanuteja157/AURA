import React, { useCallback, useEffect, useMemo, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import {
  Sparkles,
  EyeOff,
  PhoneCall,
  Settings,
  ArrowLeft,
  Menu,
  X,
  Building2,
  HeartPulse,
  FileText,
  Monitor,
  MessageCircleHeart,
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

const NAV_ITEMS = [
  { id: "sanctuary", label: "Voice Sanctuary", desc: "3D voice companion", icon: MessageCircleHeart },
  { id: "care", label: "Care & Booking", desc: "Affordable clinics & appointments", icon: Building2 },
  { id: "safebridge", label: "SafeBridge", desc: "Waiting-period guided support", icon: HeartPulse },
  { id: "handoff", label: "Clinical Handoff", desc: "Consented 1-page doctor PDF", icon: FileText },
  { id: "desktop", label: "Desktop Companion", desc: "Consent-gated focus & timers", icon: Monitor },
];

export default function App() {
  const [activeTab, setActiveTab] = useState("sanctuary");
  const [menuOpen, setMenuOpen] = useState(false);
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
    <MotionConfig reducedMotion="user">
      <div className="relative flex min-h-dvh w-screen flex-col overflow-x-hidden bg-[radial-gradient(ellipse_at_50%_35%,_rgba(13,148,136,0.16),_rgba(15,23,42,0.92)_45%,_#030712_85%)] text-slate-100">
        {/* Minimal Translucent Top HUD */}
        <header className="relative z-30 flex items-center justify-between gap-2 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMenuOpen(true)}
              aria-label="Open navigation menu"
              className="inline-flex h-9 items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 text-xs font-medium text-slate-200 backdrop-blur-md transition hover:border-teal-400/40 hover:bg-white/[0.08]"
            >
              <Menu className="h-4 w-4 text-teal-300" />
              <span className="hidden sm:inline">Menu</span>
            </button>

            <div className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-teal-300 to-cyan-500 text-slate-950 shadow-md shadow-teal-500/20">
                <Sparkles className="h-4 w-4" />
              </div>
              <div>
                <h1 className="text-sm font-semibold tracking-tight text-white">AURA Sanctuary</h1>
                <p className="text-[10px] text-slate-400">Anonymous • No registration required</p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setCloaked(true)}
              title="Quick-Cloak to Study Planner (Ctrl+Shift+H)"
              className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-medium text-slate-300 backdrop-blur-md transition hover:border-teal-400/40 hover:text-white"
            >
              <EyeOff className="h-3.5 w-3.5 text-teal-300" />
              <span className="hidden sm:inline">Quick Cloak</span>
            </button>

            <button
              type="button"
              onClick={() => openEscalation([], "24/7 confidential human support is always available.")}
              className="inline-flex items-center gap-1 rounded-full border border-rose-400/35 bg-rose-500/15 px-2.5 py-1.5 text-[11px] font-semibold text-rose-100 backdrop-blur-md transition hover:bg-rose-500/25"
            >
              <PhoneCall className="h-3.5 w-3.5" />
              14416 / 112
            </button>

            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              aria-label="Open settings and privacy controls"
              className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-[11px] text-slate-300 backdrop-blur-md transition hover:border-teal-400/40 hover:text-white"
            >
              <Settings className="h-3.5 w-3.5 text-teal-300" />
              <span className="hidden sm:inline">{onlineCount}/3 Online</span>
            </button>
          </div>
        </header>

        {/* Fullscreen Voice-First Sanctuary Canvas */}
        <main className="relative z-10 flex flex-1 flex-col">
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
        </main>

        {/* Minimal Frosted Navigation Drawer (Hidden unless requested) */}
        <AnimatePresence>
          {menuOpen ? (
            <motion.div
              key="nav-backdrop"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMenuOpen(false)}
              className="fixed inset-0 z-40 flex justify-start bg-slate-950/65 backdrop-blur-sm"
            >
              <motion.nav
                key="nav-drawer"
                initial={{ x: -320, opacity: 0.7 }}
                animate={{ x: 0, opacity: 1 }}
                exit={{ x: -320, opacity: 0 }}
                transition={{ type: "spring", stiffness: 320, damping: 32 }}
                onClick={(e) => e.stopPropagation()}
                aria-label="AURA workspace navigation"
                className="flex h-full w-full max-w-xs flex-col gap-3 border-r border-white/10 bg-[#071121]/95 p-5 shadow-2xl"
              >
                <div className="flex items-center justify-between border-b border-white/10 pb-3">
                  <span className="text-sm font-semibold text-white">AURA Workspaces</span>
                  <button
                    type="button"
                    onClick={() => setMenuOpen(false)}
                    aria-label="Close navigation menu"
                    className="rounded-full p-1.5 text-slate-400 hover:bg-white/10 hover:text-white"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                <div className="space-y-2">
                  {NAV_ITEMS.map((item) => {
                    const Icon = item.icon;
                    const active = activeTab === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          setActiveTab(item.id);
                          setMenuOpen(false);
                        }}
                        className={`flex w-full items-center gap-3 rounded-2xl border px-3.5 py-2.5 text-left transition ${
                          active
                            ? "border-teal-400/40 bg-teal-500/15 text-teal-100"
                            : "border-white/5 bg-white/[0.03] text-slate-300 hover:border-teal-400/25 hover:text-white"
                        }`}
                      >
                        <Icon className="h-4 w-4 shrink-0 text-teal-300" />
                        <div>
                          <div className="text-xs font-semibold">{item.label}</div>
                          <div className="text-[11px] text-slate-400">{item.desc}</div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </motion.nav>
            </motion.div>
          ) : null}
        </AnimatePresence>

        {/* Secondary Feature Sheet (Care, SafeBridge, Handoff, Desktop) */}
        <AnimatePresence>
          {activeTab !== "sanctuary" ? (
            <motion.div
              key="secondary-sheet-backdrop"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="fixed inset-0 z-30 flex flex-col overflow-y-auto bg-[#030712]/90 px-4 py-4 backdrop-blur-xl sm:px-8 sm:py-6"
            >
              <motion.div
                key={`sheet-${activeTab}`}
                initial={{ opacity: 0, y: 18, scale: 0.985 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: 12, scale: 0.985 }}
                transition={{ duration: 0.22 }}
                className="mx-auto w-full max-w-5xl"
              >
                <div className="mb-4 flex items-center justify-between">
                  <button
                    type="button"
                    onClick={() => setActiveTab("sanctuary")}
                    className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.05] px-4 py-1.5 text-xs font-medium text-slate-200 hover:border-teal-400/40 hover:text-white"
                  >
                    <ArrowLeft className="h-3.5 w-3.5 text-teal-300" />
                    Back to Voice Sanctuary
                  </button>

                  <span className="text-xs font-medium text-teal-200/80">
                    {NAV_ITEMS.find((i) => i.id === activeTab)?.label}
                  </span>
                </div>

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
              </motion.div>
            </motion.div>
          ) : null}
        </AnimatePresence>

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
    </MotionConfig>
  );
}
