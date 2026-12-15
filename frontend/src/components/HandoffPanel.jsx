import React, { useState } from "react";
import { FileText, Check, Download, Edit3, ShieldCheck, AlertTriangle } from "lucide-react";

export default function HandoffPanel({ api, services, sessionId, patientAlias }) {
  const [draft, setDraft] = useState(null);
  const [symptomsText, setSymptomsText] = useState("");
  const [functionalText, setFunctionalText] = useState("");
  const [notes, setNotes] = useState("");
  const [approved, setApproved] = useState(false);
  const [exported, setExported] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [loading, setLoading] = useState(false);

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
        symptom_history: symptomsText
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        functional_difficulties: functionalText
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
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
      <div className="rounded-2xl border border-amber-500/30 bg-[#0b1628]/90 p-6">
        <div className="flex items-center gap-3 text-amber-200">
          <AlertTriangle className="h-5 w-5" />
          <h2 className="text-base font-semibold">Clinical Handoff Backend Offline (Port 8003)</h2>
        </div>
        <p className="mt-2 text-sm text-slate-300">
          Start Tarun’s Healthcare Backend (`127.0.0.1:8003`) to preview, edit, approve, and
          download your 1-page clinical handoff PDF.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-teal-500/20 bg-[#0b1628]/85 p-5">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <FileText className="h-5 w-5 text-teal-300" />
            Patient-Approved One-Page Clinical Handoff
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Preview your symptom history, sleep trends, and screening notes, correct anything you wish,
            and approve before PDF generation. Protected by session isolation.
          </p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={handlePreview}
          className="rounded-xl bg-teal-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-teal-400 disabled:opacity-50"
        >
          {draft ? "Refresh Preview" : "Preview Clinical Summary"}
        </button>
      </div>

      {errorMsg ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {errorMsg}
        </div>
      ) : null}

      {draft ? (
        <div className="space-y-4 rounded-2xl border border-slate-800 bg-[#0b1628]/85 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3 text-xs">
            <span className="text-slate-300">
              Draft <span className="font-mono text-teal-300">{draft.draft_id}</span> • Status:{" "}
              <strong className={approved ? "text-emerald-300" : "text-amber-300"}>
                {approved ? "Approved by Patient" : "Pending Patient Approval"}
              </strong>
            </span>
            <span className="text-slate-400">{draft.appointment_status}</span>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="flex items-center gap-1.5 text-xs font-semibold text-teal-100">
                <Edit3 className="h-3.5 w-3.5" /> Symptom History (Editable)
              </label>
              <textarea
                rows={4}
                value={symptomsText}
                onChange={(e) => setSymptomsText(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-900/75 p-3 text-xs text-white focus:border-teal-400 focus:outline-none"
              />
            </div>

            <div>
              <label className="flex items-center gap-1.5 text-xs font-semibold text-teal-100">
                <Edit3 className="h-3.5 w-3.5" /> Functional Difficulties (Editable)
              </label>
              <textarea
                rows={4}
                value={functionalText}
                onChange={(e) => setFunctionalText(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-900/75 p-3 text-xs text-white focus:border-teal-400 focus:outline-none"
              />
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3 text-xs">
              <div className="font-semibold text-teal-100">Sleep Trends Captured</div>
              {draft.sleep_trends?.length > 0 ? (
                <ul className="mt-1.5 space-y-1 text-slate-300">
                  {draft.sleep_trends.map((st, idx) => (
                    <li key={idx}>
                      {st.date}: {st.sleep_hours}h (quality {st.sleep_quality}/5) — {st.note}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-slate-400">No sleep check-ins recorded yet.</p>
              )}
            </div>

            <div>
              <label className="flex items-center gap-1.5 text-xs font-semibold text-teal-100">
                <Edit3 className="h-3.5 w-3.5" /> Personal Preferences & Clinician Notes
              </label>
              <textarea
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g., Prefer afternoon telehealth sessions..."
                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-900/75 p-3 text-xs text-white focus:border-teal-400 focus:outline-none"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-4">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={loading}
                onClick={() => handleSaveAndApprove(approved)}
                className="rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                Save Corrections
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => handleSaveAndApprove(!approved)}
                className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                  approved
                    ? "bg-emerald-500/20 text-emerald-200 border border-emerald-400/50"
                    : "bg-amber-500/20 text-amber-100 border border-amber-400/40"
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
              className="inline-flex items-center gap-1.5 rounded-xl bg-teal-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-teal-400 disabled:opacity-40"
            >
              <FileText className="h-4 w-4" /> Generate 1-Page Handoff PDF
            </button>
          </div>
        </div>
      ) : null}

      {exported ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-400/40 bg-emerald-950/25 p-4 text-xs">
          <div>
            <div className="font-semibold text-emerald-200">
              Clinical Handoff PDF Ready ({exported.page_count} page)
            </div>
            <div className="mt-0.5 font-mono text-slate-300">
              ID: {exported.handoff_id} • File: {exported.pdf_filename}
            </div>
          </div>
          <a
            href={api.getHandoffPdfUrl(exported.download_url)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 font-semibold text-slate-950 hover:bg-emerald-400"
          >
            <Download className="h-4 w-4" /> Download 1-Page PDF
          </a>
        </div>
      ) : null}
    </div>
  );
}
