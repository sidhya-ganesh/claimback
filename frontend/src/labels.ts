/** Plain words for the API's codes, in one place so every part of the page says the same thing. */
export const VERDICTS: Record<string, { label: string; badge: string; stripe: string }> = {
  FILE: { label: "Can file", badge: "bg-green-50 text-green-800 ring-green-600/30", stripe: "bg-green-600" },
  ASK_SELLER: { label: "Needs documents", badge: "bg-amber-50 text-amber-800 ring-amber-600/30", stripe: "bg-amber-500" },
  WAIT: { label: "Too early", badge: "bg-slate-100 text-slate-700 ring-slate-400/40", stripe: "bg-slate-400" },
  REFUSE: { label: "Can't claim", badge: "bg-red-50 text-red-800 ring-red-600/30", stripe: "bg-red-600" },
};

export const CLAIM_STATUSES: Record<string, { label: string; badge: string }> = {
  pending_approval: { label: "Waiting for your approval", badge: "bg-amber-50 text-amber-800 ring-amber-600/30" },
  approved: { label: "Approved", badge: "bg-green-50 text-green-800 ring-green-600/30" },
  rejected: { label: "Rejected", badge: "bg-slate-100 text-slate-700 ring-slate-400/40" },
};

export const PROBLEMS: Record<string, string> = {
  lost: "Lost package",
  damaged: "Damaged item",
  missing_contents: "Missing items",
};

export const BADGE = "inline-flex items-center rounded px-2 py-0.5 text-xs font-semibold ring-1 ring-inset";
