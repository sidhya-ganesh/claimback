import { useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import Upload from "./Upload";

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
    <div className="mx-auto mt-10 max-w-md rounded border border-rule bg-white p-6 flex flex-col gap-4">
      <h2 className="text-xl font-bold">No shipments yet</h2>
      <p className="text-slate-700">
        Upload your shipments to see which ones you can get money back for, or look around with sample data first.
      </p>
      <button
        onClick={trySample}
        disabled={loading}
        className="rounded bg-postal px-5 py-2 font-semibold text-white hover:bg-postal-dark disabled:opacity-50"
      >
        {loading ? "Adding sample shipments…" : "Try sample data"}
      </button>
      <Upload onDone={onDone} />
      {error && <p className="text-sm text-stamp">{error}</p>}
    </div>
  );
}
