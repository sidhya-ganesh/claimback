import { useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";

/** Shown to a new account with no shipments yet. */
export default function Onboarding({ onDone }: { onDone: () => void }) {
  const { getToken } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function trySample() {
    setLoading(true);
    setError(null);
    try {
      await apiFetch("/sample-data", getToken, { method: "POST" });
      onDone();                                   // reload the page's data, now with shipments
    } catch (e) {
      setError((e as Error).message);
      setLoading(false);
    }
  }

  return (
    <div className="w-full max-w-md rounded-lg border bg-white p-6 text-center flex flex-col gap-4">
      <h2 className="text-xl font-semibold text-slate-800">No shipments yet</h2>
      <p className="text-slate-600">
        Upload your shipments to see which ones you can get money back for, or look around with sample data first.
      </p>
      <button
        onClick={trySample}
        disabled={loading}
        className="px-5 py-2 rounded-lg bg-slate-900 text-white hover:bg-slate-700 disabled:opacity-50"
      >
        {loading ? "Adding sample shipments…" : "Try sample data"}
      </button>
      <button disabled className="px-5 py-2 rounded-lg border border-slate-300 text-slate-400">
        Upload a CSV (coming next)
      </button>
      {error && <p className="text-sm text-red-600">{error}</p>}
    </div>
  );
}
