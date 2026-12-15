import React, { useEffect, useState } from "react";
import { Settings, Trash2, RefreshCw, ShieldCheck, Server, ArrowLeft } from "lucide-react";

export default function SettingsPrivacyModal({
  config,
  services,
  onSaveConfig,
  onRefreshServices,
  onWipeAllData,
  onBack,
  isPage = true,
  open = true,
  onClose,
}) {
  const [form, setForm] = useState(config);
  const [wipedNotice, setWipedNotice] = useState(false);

  useEffect(() => {
    setForm(config);
  }, [config, open]);

  if (!isPage && !open) return null;

  const handleSave = async (e) => {
    e.preventDefault();
    const saved = onSaveConfig(form);
    await onRefreshServices(saved);
  };

  const renderBadge = (label, info) => (
    <div className="flex items-center justify-between rounded-xl border border-[#E5E3D8] bg-[#FAF8F2] px-3.5 py-2.5 text-xs">
      <span className="font-medium text-[#1F2923]">{label}</span>
      <span
        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
          info?.available
            ? "bg-[#E9F0EA] text-[#1F4D36]"
            : "bg-stone-200 text-stone-600"
        }`}
      >
        {info?.available ? `Online (${info.mode || "ok"})` : "Offline"}
      </span>
    </div>
  );

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-[#1F2923]">
            <Settings className="h-6 w-6 text-[#1F4D36]" />
            Settings &amp; Privacy Controls
          </h1>
          <p className="mt-1 text-xs text-[#525E57]">
            Manage local session privacy, service endpoints, and cloud AI/voice consent preferences.
          </p>
        </div>
        {(onBack || onClose) ? (
          <button
            type="button"
            onClick={onBack || onClose}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#D4DFD5] bg-white px-3.5 py-2 text-xs font-semibold text-[#1F4D36] hover:bg-[#F2F6F2] cursor-pointer"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Return to AURA
          </button>
        ) : null}
      </div>

      {/* Live Service Health */}
      <div className="space-y-3 rounded-2xl border border-[#E5E3D8] bg-white p-6">
        <div className="flex items-center justify-between text-xs font-semibold text-[#1F4D36]">
          <span className="inline-flex items-center gap-1.5">
            <Server className="h-4 w-4" /> Live Service Health
          </span>
          <button
            type="button"
            onClick={() => onRefreshServices()}
            className="inline-flex items-center gap-1 font-semibold text-[#1F4D36] hover:underline cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Re-probe
          </button>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2">
          {renderBadge("Unified Core (8000)", services?.unified)}
          {renderBadge("Desktop Agent (8001 / 8000)", services?.desktop)}
          {renderBadge("AI Engine (8002 / 8000)", services?.ai)}
          {renderBadge("Healthcare & SafeBridge (8003 / 8000)", services?.healthcare)}
        </div>

        {services?.ai?.available ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E5E3D8] bg-[#FAF8F2] px-3.5 py-2 text-xs">
            <span className="text-[#4B5850]">
              Primary: <strong className="text-[#1F2923]">{services.ai.model || "gemini-3.5-flash-lite"}</strong>
              {services.ai.openaiConfigured ? ` • Fallback: ${services.ai.openaiModel || "gpt-4o-mini"}` : ""}
            </span>
            <span className={services.ai.geminiConfigured ? "font-semibold text-[#1F4D36]" : "font-semibold text-amber-700"}>
              {services.ai.geminiConfigured
                ? services.ai.openaiConfigured
                  ? "Gemini + OpenAI Keys Ready"
                  : "Live Gemini Key Configured"
                : "Offline Fallback Mode (No API Key)"}
            </span>
          </div>
        ) : null}
      </div>

      {/* Privacy & Local Session Deletion */}
      <div className="rounded-2xl border border-rose-200 bg-white p-6 text-xs">
        <div className="flex items-center gap-2 text-sm font-semibold text-[#9F1239]">
          <ShieldCheck className="h-4 w-4" /> Privacy &amp; Local Data Controls
        </div>
        <p className="mt-1.5 leading-relaxed text-[#525E57]">
          AURA requires no login. Conversations remain stored locally on this device unless you grant
          explicit informed consent for cloud AI/TTS. Credentials and unrelated desktop files are always
          blocked automatically. Wiping local data clears all conversation history and starts a fresh
          anonymous session ID immediately.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => {
              onWipeAllData();
              setWipedNotice(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#9F1239] px-4 py-2 font-semibold text-white hover:bg-[#881337] cursor-pointer"
          >
            <Trash2 className="h-3.5 w-3.5" /> Wipe All Local Session Data
          </button>
          {wipedNotice ? (
            <span className="font-semibold text-[#1F4D36]">Local session data wiped cleanly.</span>
          ) : null}
        </div>
      </div>

      {/* Configurable Endpoint URLs */}
      <form onSubmit={handleSave} className="space-y-4 rounded-2xl border border-[#E5E3D8] bg-white p-6 text-xs">
        <div className="text-sm font-semibold text-[#1F2923]">Configurable API Base URLs</div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="font-medium text-[#525E57]">Routing Mode</label>
            <select
              value={form.routingMode}
              onChange={(e) => setForm({ ...form, routingMode: e.target.value })}
              className="mt-1 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-[#1F2923]"
            >
              <option value="auto">Auto-Detect (Recommended)</option>
              <option value="unified">Unified Server (8000)</option>
              <option value="standalone">Standalone Ports (8001/8002/8003)</option>
            </select>
          </div>
          <div>
            <label className="font-medium text-[#525E57]">Unified Server URL</label>
            <input
              type="text"
              value={form.unifiedUrl}
              onChange={(e) => setForm({ ...form, unifiedUrl: e.target.value })}
              className="mt-1 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-[#1F2923]"
            />
          </div>
          <div>
            <label className="font-medium text-[#525E57]">Desktop Agent URL (8001)</label>
            <input
              type="text"
              value={form.desktopUrl}
              onChange={(e) => setForm({ ...form, desktopUrl: e.target.value })}
              className="mt-1 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-[#1F2923]"
            />
          </div>
          <div>
            <label className="font-medium text-[#525E57]">AI Engine URL (8002)</label>
            <input
              type="text"
              value={form.aiUrl}
              onChange={(e) => setForm({ ...form, aiUrl: e.target.value })}
              className="mt-1 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-[#1F2923]"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="font-medium text-[#525E57]">Healthcare &amp; SafeBridge URL (8003)</label>
            <input
              type="text"
              value={form.healthcareUrl}
              onChange={(e) => setForm({ ...form, healthcareUrl: e.target.value })}
              className="mt-1 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-[#1F2923]"
            />
          </div>
        </div>
        <button
          type="submit"
          className="rounded-xl bg-[#1F4D36] px-5 py-2.5 font-semibold text-white hover:bg-[#163827] cursor-pointer"
        >
          Save &amp; Re-Check Services
        </button>
      </form>
    </div>
  );
}
