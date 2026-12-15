import React, { useEffect, useState } from "react";
import { FileText, Check, Download, Edit3, ShieldCheck, AlertTriangle } from "lucide-react";

export default function HandoffPanel({ api, services, sessionId, patientAlias, agentState }) {
  const [draft, setDraft] = useState(null);
  const [symptomsText, setSymptomsText] = useState("");
  const [functionalText, setFunctionalText] = useState("");
  const [notes, setNotes] = useState("");
  const [approved, setApproved] = useState(false);
  const [exported, setExported] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const incoming = agentState?.handoffDraft;
    if (!incoming) return;
    if (incoming.handoff_id) {
      setExported(incoming);
    } else if (incoming.draft_id) {
      setDraft(incoming);
      setSymptomsText((incoming.symptom_history || []).join("\n"));
      setFunctionalText((incoming.functional_difficulties || []).join("\n"));
      setNotes(incoming.notes || "");
      setApproved(Boolean(incoming.patient_approved));
    }
  }, [agentState?.handoffDraft]);

  const handlePreview = async () => {
    setLoading(true);
    setErrorMsg("");
    setExported(null);
    try {
      const res = await api.previewHandoff({
        session_id: sessionId,
        patient_id: patientAlias || "anonymous_local",
        patient_alias: patientAlias || "Anonymous Local Session",
      });
      setDraft(res);
      setSymptomsText((res.symptom_history || []).join("\n"));
      setFunctionalText((res.functional_difficulties || []).join("\n"));
      setNotes(res.notes || "");
      setApproved(Boolean(res.patient_approved));
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveAndApprove = async (nextApproved = approved) => {
    if (!draft) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const updated = await api.updateHandoffPreview(draft.draft_id, {
        session_id: sessionId,
        symptom_history: symptomsText.split("\n").map((s) => s.trim()).filter(Boolean),
        functional_difficulties: functionalText.split("\n").map((s) => s.trim()).filter(Boolean),
        notes,
        patient_approved: nextApproved,
      });
      setDraft(updated);
      setApproved(Boolean(updated.patient_approved));
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleGeneratePdf = async () => {
    if (!draft) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.generateHandoff({
        session_id: sessionId,
        patient_id: patientAlias || "anonymous_local",
        draft_id: draft.draft_id,
        patient_approved: approved,
      });
      setExported(res);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  if (!services?.healthcare?.available) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-6">
          <div className="flex items-center gap-3 text-amber-900">
            <AlertTriangle className="h-5 w-5" />
            <h2 className="text-base font-semibold">Clinical Handoff Backend Offline (Port 8003)</h2>
          </div>
          <p className="mt-2 text-sm text-[#4B5850]">
            Start the Healthcare Backend to preview, edit, approve, and download your 1-page clinical handoff PDF.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#E5E3D8] bg-white p-6">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-[#1F2923]">
            <FileText className="h-6 w-6 text-[#1F4D36]" />
            Clinical Handoff Summary
          </h1>
          <p className="mt-1 text-xs text-[#525E57]">
            Preview your symptom timeline, sleep patterns, and functional notes, edit anything freely, and approve before generating a 1-page clinician PDF.
          </p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={handlePreview}
          className="rounded-xl bg-[#1F4D36] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#163827] disabled:opacity-50 cursor-pointer"
        >
          {draft ? "Refresh Preview" : "Preview Clinical Summary"}
        </button>
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs text-rose-800">{errorMsg}</div>
      ) : null}

      {draft ? (
        <div className="space-y-5 rounded-2xl border border-[#E5E3D8] bg-white p-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E3D8] pb-3 text-xs">
            <span className="text-[#4B5850]">
              Draft <span className="font-mono font-semibold text-[#1F4D36]">{draft.draft_id}</span> • Status:{" "}
              <strong className={approved ? "text-[#1F4D36]" : "text-amber-700"}>
                {approved ? "Approved by Patient" : "Pending Patient Approval"}
              </strong>
            </span>
            <span className="text-[#525E57]">{draft.appointment_status}</span>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="flex items-center gap-1.5 text-xs font-semibold text-[#1F2923]">
                <Edit3 className="h-3.5 w-3.5 text-[#1F4D36]" /> Symptom History (Editable)
              </label>
              <textarea
                rows={4}
                value={symptomsText}
                onChange={(e) => setSymptomsText(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] p-3 text-xs text-[#1F2923] focus:border-[#1F4D36] focus:bg-white focus:outline-none"
              />
            </div>

            <div>
              <label className="flex items-center gap-1.5 text-xs font-semibold text-[#1F2923]">
                <Edit3 className="h-3.5 w-3.5 text-[#1F4D36]" /> Functional Difficulties (Editable)
              </label>
              <textarea
                rows={4}
                value={functionalText}
                onChange={(e) => setFunctionalText(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] p-3 text-xs text-[#1F2923] focus:border-[#1F4D36] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-[#E5E3D8] bg-[#FAF8F2] p-4 text-xs">
              <div className="font-semibold text-[#1F2923]">Sleep Trends Captured</div>
              {draft.sleep_trends?.length > 0 ? (
                <ul className="mt-1.5 space-y-1 text-[#4B5850]">
                  {draft.sleep_trends.map((st, idx) => (
                    <li key={idx}>
                      {st.date}: {st.sleep_hours}h (quality {st.sleep_quality}/5) — {st.note}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-[#525E57]">No sleep check-ins recorded yet.</p>
              )}
            </div>

            <div>
              <label className="flex items-center gap-1.5 text-xs font-semibold text-[#1F2923]">
                <Edit3 className="h-3.5 w-3.5 text-[#1F4D36]" /> Personal Preferences &amp; Clinician Notes
              </label>
              <textarea
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g., Prefer afternoon telehealth sessions..."
                className="mt-1.5 w-full rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] p-3 text-xs text-[#1F2923] focus:border-[#1F4D36] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E5E3D8] pt-4">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={loading}
                onClick={() => handleSaveAndApprove(approved)}
                className="rounded-xl border border-[#D5D3C7] bg-[#FAF8F2] px-3.5 py-2 text-xs font-medium text-[#1F2923] hover:bg-[#E9F0EA] cursor-pointer"
              >
                Save Corrections
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => handleSaveAndApprove(!approved)}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-4 py-2 text-xs font-semibold transition cursor-pointer ${
                  approved
                    ? "border-[#8AA68F] bg-[#E9F0EA] text-[#1F4D36]"
                    : "border-amber-300 bg-amber-50 text-amber-900"
                }`}
              >
                {approved ? <ShieldCheck className="h-4 w-4" /> : <Check className="h-4 w-4" />}
                {approved ? "Patient Approved (Click to Revoke)" : "Approve Summary for Export"}
              </button>
            </div>

            <button
              type="button"
              disabled={loading || !approved}
              onClick={handleGeneratePdf}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#1F4D36] px-4 py-2 text-xs font-semibold text-white hover:bg-[#163827] disabled:opacity-40 cursor-pointer"
            >
              <FileText className="h-4 w-4" /> Generate 1-Page Handoff PDF
            </button>
          </div>
        </div>
      ) : null}

      {exported ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#8AA68F] bg-[#F2F6F2] p-5 text-xs">
          <div>
            <div className="font-semibold text-[#1F4D36]">Clinical Handoff PDF Ready ({exported.page_count} page)</div>
            <div className="mt-0.5 font-mono text-[#4B5850]">
              ID: {exported.handoff_id} • File: {exported.pdf_filename}
            </div>
          </div>
          <a
            href={api.getHandoffPdfUrl(exported.download_url)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#1F4D36] px-4 py-2 font-semibold text-white hover:bg-[#163827]"
          >
            <Download className="h-4 w-4" /> Download 1-Page PDF
          </a>
        </div>
      ) : null}
    </div>
  );
}
