"use client";

import { useState } from "react";
import { ArrowUp, Code2, Loader2, MessageCircleQuestionMark } from "lucide-react";
import { columnLabel, formatCell, MAX_QUESTION, type AskAnswer, type AskStatus } from "@/lib/ask";

const SHOW_ROWS = 50;

function AnswerCard({ a }: { a: AskAnswer }) {
  const shown = a.rows.slice(0, SHOW_ROWS);
  return (
    <article className="card space-y-4" aria-live="polite">
      <div>
        <p className="eyebrow">You asked</p>
        <p className="mt-1 font-medium text-slate-900">{a.question}</p>
      </div>
      <p
        className={`text-lg leading-relaxed ${
          a.status === "answered" ? "text-slate-900" : "text-amber-800"
        }`}
      >
        {a.answer}
      </p>
      {a.columns.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="min-w-full text-sm">
            <thead className="bg-slate-50 text-left text-slate-600">
              <tr>
                {a.columns.map((c, i) => (
                  <th key={i} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                    {columnLabel(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {shown.map((row, r) => (
                <tr key={r}>
                  {row.map((v, i) => (
                    <td key={i} className={`whitespace-nowrap px-3 py-1.5 ${typeof v === "number" ? "text-right tabular-nums" : ""}`}>
                      {formatCell(v)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {(a.rows.length > SHOW_ROWS || a.truncated) && (
            <p className="border-t border-slate-100 px-3 py-2 text-xs text-slate-500">
              Showing the first {shown.length} rows.
            </p>
          )}
          {a.rows.length === 0 && <p className="px-3 py-2 text-sm text-slate-500">No rows.</p>}
        </div>
      )}
      {a.sql && (
        <details className="group text-sm">
          <summary className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-600 hover:text-slate-900">
            <Code2 size={16} /> The query behind this answer
          </summary>
          <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded-xl bg-slate-900 p-3 text-xs leading-relaxed text-slate-100">
            {a.sql}
          </pre>
        </details>
      )}
      <p className="text-xs text-slate-500">
        Written by {a.model || "the AI model"} from the table above
        {a.cached ? " (asked before, so answered from memory)" : ` in ${(a.ms / 1000).toFixed(1)} s`}. AI can
        misread a question: check the numbers in the table.
      </p>
    </article>
  );
}

/** The question box, example questions and the answers asked this visit (newest first). */
export function AskBox({ status }: { status: AskStatus }) {
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answers, setAnswers] = useState<AskAnswer[]>([]);
  const [remaining, setRemaining] = useState(status.remaining_today);

  async function ask(text: string) {
    const q = text.trim();
    if (q.length < 3 || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(typeof body.detail === "string" ? body.detail : "Something went wrong; please try again.");
        return;
      }
      setAnswers((prev) => [body as AskAnswer, ...prev].slice(0, 6));
      setRemaining((body as AskAnswer).remaining_today);
      setQuestion("");
    } catch {
      setError("Could not reach TransitIQ; check your connection.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <form
        className="card space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          ask(question);
        }}
      >
        <label htmlFor="ask-q" className="label">
          Your question
        </label>
        <div className="relative">
          <textarea
            id="ask-q"
            className="field min-h-[88px] resize-y pr-14"
            maxLength={MAX_QUESTION}
            placeholder="e.g. Which line is most on time in the evening rush?"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                ask(question);
              }
            }}
          />
          <button
            type="submit"
            className="btn absolute bottom-2.5 right-2.5 h-10 w-10 rounded-full p-0"
            disabled={busy || question.trim().length < 3 || remaining <= 0}
            aria-label="Ask"
          >
            {busy ? <Loader2 size={18} className="animate-spin" /> : <ArrowUp size={18} />}
          </button>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <span>
            {remaining > 0 ? `${remaining} of ${status.per_day} questions left today` : "No questions left today; back tomorrow."}
          </span>
          <span>{question.length}/{MAX_QUESTION}</span>
        </div>
        {error && (
          <p role="alert" className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900">
            {error}
          </p>
        )}
      </form>

      {answers.length === 0 && (
        <div>
          <p className="eyebrow mb-2">Try one of these</p>
          <div className="flex flex-wrap gap-2">
            {status.examples.map((ex) => (
              <button key={ex} type="button" className="chip text-left" disabled={busy || remaining <= 0} onClick={() => ask(ex)}>
                <MessageCircleQuestionMark size={14} className="shrink-0 text-brand-600" /> {ex}
              </button>
            ))}
          </div>
        </div>
      )}
      {busy && (
        <div className="card flex items-center gap-3 text-sm text-slate-600">
          <Loader2 size={18} className="animate-spin text-brand-600" /> Looking it up in the data…
        </div>
      )}
      {answers.map((a, i) => (
        <AnswerCard key={`${answers.length - i}`} a={a} />
      ))}
    </div>
  );
}
