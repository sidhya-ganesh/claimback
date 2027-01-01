import { useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** onAnswered lets the page reload its lists, since the agent may have drafted claims. */
export default function AskBox({ onAnswered }: { onAnswered?: () => void }) {
  const { getToken } = useAuth();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask(e: React.FormEvent) {
    e.preventDefault();                      // stop the page from reloading
    if (!question.trim()) return;            // ignore empty questions
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch("/ask", getToken, {
        method: "POST",
        body: JSON.stringify({ question }),
      });
      setAnswer(data.answer);
      onAnswered?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="w-full max-w-md flex flex-col gap-3">
      <form onSubmit={ask} className="flex gap-2">
        <input
          className="flex-1 rounded-lg border px-3 py-2"
          placeholder="e.g. Is anything urgent?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button
          type="submit"
          className="px-4 py-2 rounded-lg bg-slate-900 text-white disabled:opacity-50"
          disabled={loading}
        >
          {loading ? "Thinking…" : "Ask"}
        </button>
      </form>

      {error && <p className="text-red-600">{error}</p>}
      {answer && (
        <div className="rounded-lg border bg-white p-4 prose prose-sm max-w-none overflow-x-auto">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{answer}</ReactMarkdown>
        </div>
      )}
    </div>
  );
}