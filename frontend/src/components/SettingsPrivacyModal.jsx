import React, { useEffect, useState } from "react";
import { Settings, Trash2, RefreshCw, X, ShieldCheck, Server } from "lucide-react";

export default function SettingsPrivacyModal({
  open,
  onClose,
  config,
  services,
  onSaveConfig,
  onRefreshServices,
  onWipeAllData,
}) {
  const [form, setForm] = useState(config);
  const [wipedNotice, setWipedNotice] = useState(false);

  useEffect(() => {
    setForm(config);
  }, [config, open]);

  if (!open) return null;

  const handleSave = async (e) => {
    e.preventDefault();
    const saved = onSaveConfig(form);
    await onRefreshServices(saved);
  };

  const renderBadge = (label, info) => (
    <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-2 text-xs">
      <span className="font-medium text-slate-200">{label}</span>
      <span
        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
          info?.available
            ? "bg-emerald-500/20 text-emerald-200"
            : "bg-slate-800 text-slate-400"
        }`}
      >
        {info?.available ? `Online (${info.mode || "ok"})` : "Offline"}
      </span>
    </div>
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-labelledby="settings-title"
    >
      <div className="w-full max-w-xl rounded-2xl border border-teal-500/25 bg-[#0b1628] p-6 shadow-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between">
          <h2 id="settings-title" className="flex items-center gap-2 text-base font-semibold text-white">
            <Settings className="h-5 w-5 text-teal-300" />
            Service Connections & Privacy Controls
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close settings"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Live Service Status */}
        <div className="mt-4 space-y-2">
          <div className="flex items-center justify-between text-xs font-semibold text-teal-200">
            <span className="inline-flex items-center gap-1.5">
              <Server className="h-4 w-4" /> Live Service Health
            </span>
            <button
              type="button"
              onClick={() => onRefreshServices()}
              className="inline-flex items-center gap-1 text-teal-300 hover:underline"
            >
              <RefreshCw className="h-3 w-3" /> Re-probe
            </button>
          </div>
          {renderBadge("Unified Core (8000)", services?.unified)}
          {renderBadge("Desktop Agent (8001 / 8000)", services?.desktop)}
          {renderBadge("AI Engine (8002 / 8000)", services?.ai)}
          {services?.ai?.available ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-900/50 px-3 py-1.5 text-[11px]">
              <span className="text-slate-300">
                Primary: {services.ai.model || "gemini-4-hydrogen"}
                {services.ai.openaiConfigured ? ` • Fallback: ${services.ai.openaiModel || "gpt-4o-mini"}` : ""}
              </span>
              <span
                className={
                  services.ai.geminiConfigured ? "text-emerald-300" : "text-amber-300"
                }
              >
                {services.ai.geminiConfigured
                  ? services.ai.openaiConfigured
                    ? "Gemini + OpenAI Keys Ready"
                    : "Live Gemini Key Configured"
                  : "Offline Fallback Mode (No API Key)"}
              </span>
            </div>
          ) : null}
          {renderBadge("Healthcare & SafeBridge (8003 / 8000)", services?.healthcare)}
        </div>

        {/* Configurable Base URLs */}
        <form onSubmit={handleSave} className="mt-5 space-y-3 border-t border-slate-800 pt-4 text-xs">
          <div className="font-semibold text-teal-200">Configurable API Base URLs</div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="text-slate-400">Routing Mode</label>
              <select
                value={form.routingMode}
                onChange={(e) => setForm({ ...form, routingMode: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              >
                <option value="auto">Auto-Detect (Recommended)</option>
                <option value="unified">Unified Server (8000)</option>
                <option value="standalone">Standalone Ports (8001/8002/8003)</option>
              </select>
            </div>
            <div>
              <label className="text-slate-400">Unified Server URL</label>
              <input
                type="text"
                value={form.unifiedUrl}
                onChange={(e) => setForm({ ...form, unifiedUrl: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="text-slate-400">Desktop Agent URL (8001)</label>
              <input
                type="text"
                value={form.desktopUrl}
                onChange={(e) => setForm({ ...form, desktopUrl: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="text-slate-400">AI Engine URL (8002)</label>
              <input
                type="text"
                value={form.aiUrl}
                onChange={(e) => setForm({ ...form, aiUrl: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="text-slate-400">Healthcare & SafeBridge URL (8003)</label>
              <input
                type="text"
                value={form.healthcareUrl}
                onChange={(e) => setForm({ ...form, healthcareUrl: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
              />
            </div>
          </div>
          <button
            type="submit"
            className="rounded-xl bg-teal-500 px-4 py-2 font-semibold text-slate-950 hover:bg-teal-400"
          >
            Save & Re-Check Services
          </button>
        </form>

        {/* Privacy & Session Deletion */}
        <div className="mt-5 rounded-xl border border-rose-500/30 bg-rose-950/20 p-4 text-xs">
          <div className="flex items-center gap-2 font-semibold text-rose-200">
            <ShieldCheck className="h-4 w-4" /> Privacy & Local Data Controls
          </div>
          <p className="mt-1 text-slate-300">
            Sessions stay anonymous on this device. Deleting wipes conversation history and starts a
            brand-new anonymous session ID immediately.
          </p>
          <div className="mt-3 flex items-center gap-3">
            <button
              type="button"
              onClick={() => {
                onWipeAllData();
                setWipedNotice(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 font-semibold text-white hover:bg-rose-500"
            >
              <Trash2 className="h-3.5 w-3.5" /> Wipe All Local Session Data
            </button>
            {wipedNotice ? (
              <span className="text-emerald-300">Local session data wiped cleanly.</span>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}
