import React from "react";
import { Mic, MicOff, MessageSquare, Send, Square, Volume2, VolumeX, AlertCircle, CheckCircle2 } from "lucide-react";

const PAGE_LABELS = {
  home: "Home",
  talk: "Talk to AURA",
  care: "Care & Booking",
  safebridge: "SafeBridge",
  resources: "Resources",
  desktop: "Desktop Companion",
  handoff: "Clinical Handoff",
  settings: "Settings & Privacy",
};

export default function PersistentVoiceDock({
  activeTab,
  agent,
  language,
  onOpenTalk,
}) {
  const {
    messages,
    input,
    setInput,
    sending,
    voiceState,
    muted,
    speechStatus,
    pendingConfirmation,
    actionBanner,
    submitMessage,
    beginListening,
    interruptAudio,
    toggleMute,
  } = agent;

  const latestAssistant = [...(messages || [])].reverse().find((m) => m.role === "assistant");

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!input.trim() || sending) return;
    submitMessage(input);
  };

  return (
    <div
      data-testid="persistent-voice-dock"
      className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 w-[calc(100%-2rem)] max-w-4xl bg-white/95 backdrop-blur-sm border border-[#DCE5DD] rounded-2xl shadow-lg px-4 py-3"
    >
      {actionBanner && actionBanner.message && (
        <div
          className={`mb-2 px-3 py-1.5 rounded-xl text-xs flex items-center gap-2 ${
            actionBanner.failed
              ? "bg-[#FDF2F2] text-[#8F2D2D] border border-[#EBC7C7]"
              : "bg-[#F3F8F4] text-[#1F4D36] border border-[#DCE5DD]"
          }`}
        >
          {actionBanner.failed ? <AlertCircle className="w-3.5 h-3.5 shrink-0" /> : <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />}
          <span className="truncate font-medium">{actionBanner.message}</span>
        </div>
      )}

      {pendingConfirmation && (
        <div className="mb-2 px-3 py-2 rounded-xl bg-[#FAF8F0] border border-[#E5DFC8] flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="min-w-0">
            <span className="font-semibold text-[#1F2924]">{pendingConfirmation.title}: </span>
            <span className="text-[#525E57]">{pendingConfirmation.confirm_prompt}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={sending}
              onClick={() => submitMessage("Yes, confirm")}
              className="px-3 py-1 rounded-lg bg-[#1F4D36] text-white font-medium hover:bg-[#173A28] disabled:opacity-50"
            >
              Confirm
            </button>
            <button
              type="button"
              disabled={sending}
              onClick={() => submitMessage("Cancel")}
              className="px-3 py-1 rounded-lg border border-[#DCE5DD] text-[#434D47] hover:bg-[#F5F5EE] disabled:opacity-50"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
        <div className="flex items-center gap-2 min-w-0 sm:max-w-[38%]">
          <span
            className={`w-2.5 h-2.5 rounded-full shrink-0 ${
              voiceState === "listening"
                ? "bg-[#1F4D36] animate-pulse"
                : voiceState === "speaking"
                  ? "bg-[#4A6B53] animate-pulse"
                  : voiceState === "thinking"
                    ? "bg-[#9A6B2F] animate-pulse"
                    : "bg-[#B7C9BA]"
            }`}
          />
          <div className="min-w-0">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#526056]">
              AURA · {PAGE_LABELS[activeTab] || activeTab} · {language.toUpperCase()}
              {speechStatus ? ` · ${speechStatus}` : ""}
            </div>
            <p className="text-xs text-[#2C3530] truncate">
              {latestAssistant?.text || "Ask AURA by voice or text across any page."}
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="flex-1 flex items-center gap-2">
          <input
            type="text"
            aria-label="Ask AURA from any page"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Say 'Find a government hospital', 'Open SafeBridge', 'Return to Home'..."
            className="flex-1 text-sm bg-[#F8F9F4] border border-[#DCE5DD] rounded-xl px-3 py-2 text-[#1F2924] focus:outline-none focus:border-[#1F4D36]"
          />
          <button
            type="submit"
            disabled={sending || !input.trim()}
            aria-label="Send command"
            className="px-3 py-2 rounded-xl bg-[#1F4D36] text-white text-xs font-medium hover:bg-[#173A28] disabled:opacity-40 flex items-center gap-1"
          >
            <Send className="w-3.5 h-3.5" />
            <span className="hidden md:inline">Send</span>
          </button>
        </form>

        <div className="flex items-center gap-1.5 justify-end shrink-0">
          <button
            type="button"
            onClick={voiceState === "listening" ? interruptAudio : beginListening}
            title={voiceState === "listening" ? "Stop listening" : "Speak to AURA"}
            aria-label={voiceState === "listening" ? "Stop listening" : "Speak to AURA"}
            className={`p-2 rounded-xl border text-xs font-medium transition-colors ${
              voiceState === "listening"
                ? "bg-[#1F4D36] text-white border-[#1F4D36]"
                : "bg-[#F3F8F4] text-[#1F4D36] border-[#DCE5DD] hover:bg-[#E7F0E8]"
            }`}
          >
            {voiceState === "listening" ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={toggleMute}
            title={muted ? "Unmute AURA" : "Mute AURA"}
            aria-label={muted ? "Unmute AURA" : "Mute AURA"}
            className="p-2 rounded-xl border border-[#DCE5DD] bg-white text-[#434D47] hover:bg-[#F5F5EE]"
          >
            {muted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
          </button>
          {(voiceState === "speaking" || voiceState === "listening") && (
            <button
              type="button"
              onClick={interruptAudio}
              title="Stop voice"
              aria-label="Stop voice"
              className="p-2 rounded-xl border border-[#E5DFC8] bg-[#FAF8F0] text-[#7A541C]"
            >
              <Square className="w-4 h-4" />
            </button>
          )}
          <button
            type="button"
            onClick={onOpenTalk}
            className="px-2.5 py-2 rounded-xl border border-[#DCE5DD] text-xs font-medium text-[#1F4D36] hover:bg-[#F3F8F4] flex items-center gap-1"
          >
            <MessageSquare className="w-3.5 h-3.5" />
            <span className="hidden lg:inline">Full Chat</span>
          </button>
        </div>
      </div>
    </div>
  );
}
