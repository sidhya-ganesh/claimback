import { useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";

/** Pick a CSV, send it, and show either what was added or every row error. */
export default function Upload({ onDone }: { onDone: () => void }) {
  const { getToken } = useAuth();
  const [loading, setLoading] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [message, setMessage] = useState<string | null>(null);

  async function send(file: File) {
    setLoading(true);
    setErrors([]);
    setMessage(null);
    try {
      const data = await apiFetch("/shipments/upload", getToken, {
        method: "POST",
        body: JSON.stringify({ csv: await file.text() }),
      });
      if (!data.ok) {
        setErrors(data.errors);
        return;
      }
      setMessage(`Added ${data.added} and updated ${data.updated} shipments.`);
      onDone();
    } catch (e) {
      setErrors([(e as Error).message]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 text-left">
      <label className="rounded border border-rule bg-white px-5 py-2 text-center font-semibold cursor-pointer hover:bg-slate-50">
        {loading ? "Checking your file…" : "Upload a CSV"}
        <input
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          disabled={loading}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) send(file);
            e.target.value = "";                  // so the same file can be picked again after a fix
          }}
        />
      </label>
      <a href="/claimback-template.csv" download className="text-sm text-slate-500 underline text-center">
        Download the template
      </a>
      {message && <p className="text-sm text-green-700">{message}</p>}
      {errors.length > 0 && (
        <div className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          <p className="font-medium">Nothing was saved. Fix these and upload again:</p>
          <ul className="list-disc ml-5 max-h-48 overflow-y-auto">
            {errors.map((err) => <li key={err}>{err}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}
