import { useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// questions a first-time visitor can click instead of guessing what to type
const SUGGESTIONS = ["Is anything urgent?", "Draft claims for everything I can file", "Which shipments can't I claim, and why?"];

/** onAnswered lets the page reload its lists, since the agent may have drafted claims. */
export default function AskBox({ onAnswered }: { onAnswered?: () => void }) {
  const { getToken } = useAuth();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask(q: string) {
    if (!q.trim() || loading) return;            // ignore empty questions and double clicks
    setQuestion(q);
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch("/ask", getToken, {
        method: "POST",
        body: JSON.stringify({ question: q }),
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
    <div className="flex flex-col gap-3">
      <form
        onSubmit={(e) => {
          e.preventDefault();                      // stop the page from reloading
          ask(question);
        }}
        className="flex gap-2"
      >
        <input
          className="flex-1 rounded border border-rule bg-white px-3 py-2"
          placeholder="Ask about your shipments"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button
          type="submit"
          className="rounded bg-postal px-4 py-2 font-semibold text-white hover:bg-postal-dark disabled:opacity-50"
          disabled={loading}
        >
          {loading ? "Thinking…" : "Ask"}
        </button>
      </form>

      <div className="flex flex-wrap gap-2">
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => ask(s)}
            disabled={loading}
            className="rounded-full border border-rule bg-white px-3 py-1 text-sm text-slate-700 hover:border-postal hover:text-postal disabled:opacity-50"
          >
            {s}
          </button>
        ))}
      </div>

      {error && <p className="text-stamp">{error}</p>}
      {answer && (
        <div className="rounded border border-rule bg-white p-4 prose prose-sm max-w-none overflow-x-auto">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{answer}</ReactMarkdown>
        </div>
      )}
    </div>
  );
}
