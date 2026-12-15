import React from "react";
import { PhoneCall, ShieldAlert, X, ExternalLink, HeartHandshake } from "lucide-react";

const VERIFIED_FALLBACK_HELPLINES = [
  {
    name: "Tele-MANAS (MoHFW Government of India 24x7 National Mental Health Helpline)",
    phone: "14416",
    alternate_phone: "1800-891-4416",
    availability: "24/7 toll-free, 20+ Indian languages",
    cost: "Free",
    official_source: "https://telemanas.mohfw.gov.in/",
  },
  {
    name: "Emergency Services (Immediate Physical Danger / Medical Crisis)",
    phone: "112",
    alternate_phone: "108",
    availability: "24/7 national emergency response",
    cost: "Free",
    official_source: "https://112.gov.in/",
  },
];

export default function EscalationModal({ open, onClose, resources = [], reason = "" }) {
  if (!open) return null;
  const list = resources.length > 0 ? resources : VERIFIED_FALLBACK_HELPLINES;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#1F2923]/40 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="escalation-title"
    >
      <div className="w-full max-w-lg rounded-2xl border border-[#E5E3D8] bg-[#FFFFF0] p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-rose-100 text-[#9F1239]">
              <ShieldAlert className="h-6 w-6" />
            </div>
            <div>
              <h2 id="escalation-title" className="text-lg font-bold text-[#1F2923]">
                Immediate Human Support
              </h2>
              <p className="text-xs text-[#525E57]">
                Free, confidential 24/7 human counselors and emergency response.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close human support dialog"
            className="rounded-lg p-1.5 text-[#525E57] hover:bg-stone-200 hover:text-[#1F2923] cursor-pointer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {reason ? (
          <div className="mt-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
            {reason}
          </div>
        ) : null}

        <div className="mt-4 space-y-3">
          {list.map((item) => (
            <div
              key={item.phone}
              className="rounded-xl border border-[#E5E3D8] bg-white p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-[#1F2923]">{item.name}</h3>
                <span className="rounded-full bg-[#E9F0EA] px-2.5 py-0.5 text-[11px] font-semibold text-[#1F4D36]">
                  {item.cost || "Free"}
                </span>
              </div>
              <p className="mt-1 text-xs text-[#525E57]">{item.availability}</p>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <a
                  href={`tel:${item.phone}`}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#1F4D36] px-3.5 py-2 text-sm font-semibold text-white hover:bg-[#163827]"
                >
                  <PhoneCall className="h-4 w-4" />
                  Call {item.phone}
                </a>
                {item.alternate_phone ? (
                  <a
                    href={`tel:${item.alternate_phone}`}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#D5D3C7] bg-[#FAF8F2] px-3 py-2 text-xs font-medium text-[#1F2923] hover:bg-[#E9F0EA]"
                  >
                    Alt: {item.alternate_phone}
                  </a>
                ) : null}
                {item.official_source ? (
                  <a
                    href={item.official_source}
                    target="_blank"
                    rel="noreferrer"
                    className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-[#1F4D36] hover:underline"
                  >
                    Official site <ExternalLink className="h-3 w-3" />
                  </a>
                ) : null}
              </div>
            </div>
          ))}
        </div>

        <div className="mt-5 flex items-center justify-between border-t border-[#E5E3D8] pt-4 text-xs text-[#525E57]">
          <span className="inline-flex items-center gap-1.5">
            <HeartHandshake className="h-4 w-4 text-[#1F4D36]" />
            You do not have to carry this alone.
          </span>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-[#D5D3C7] bg-white px-3 py-1.5 font-medium text-[#1F2923] hover:bg-[#FAF8F2] cursor-pointer"
          >
            Return to AURA
          </button>
        </div>
      </div>
    </div>
  );
}
