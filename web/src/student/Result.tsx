import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, formatDuration } from "../api";
import { Badge, Button, Card, EmptyState, PageLoader, ProgressBar, useFetch, useToast, Toast } from "../ui";

const RATINGS = [
  { value: 1, label: "Very easy" },
  { value: 2, label: "Easy" },
  { value: 3, label: "Just right" },
  { value: 4, label: "Hard" },
  { value: 5, label: "Very hard" },
];

function RatingRow({ questionId, existing }: { questionId: string; existing?: number }) {
  const [rating, setRating] = useState<number | undefined>(existing);
  const { toast, show } = useToast();
  const send = async (value: number) => {
    setRating(value);
    try {
      await api.post(`/questions/${questionId}/difficulty-rating`, { rating: value });
      show("Thanks — difficulty saved");
    } catch (err) {
      show((err as Error).message, "red");
    }
  };
  return (
    <div className="mt-3 rounded-xl bg-slate-50 p-2.5">
      <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
        How hard was this question?
      </p>
      <div className="flex flex-wrap gap-1.5">
        {RATINGS.map((item) => (
          <button
            key={item.value}
            onClick={() => send(item.value)}
            className={`rounded-lg px-2 py-1 text-[11px] font-medium ${
              rating === item.value ? "bg-brand-600 text-white" : "bg-white text-slate-600 border border-slate-200"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

export default function ResultScreen() {
  const { attemptId } = useParams();
  const { data, error, loading, reload } = useFetch<any>(() => api.get(`/attempts/${attemptId}/result`));
  const [filter, setFilter] = useState<"all" | "correct" | "incorrect" | "unattempted">("all");

  if (loading && !data) return <PageLoader label="Scoring your attempt" />;
  if (error) {
    return (
      <div className="mx-auto max-w-2xl p-5">
        <EmptyState title="Result unavailable" body={error} action={<Link to="/app" className="btn-primary">Dashboard</Link>} />
      </div>
    );
  }

  const questions: any[] = data.questions.filter((question: any) => {
    if (filter === "correct") return question.is_correct === true;
    if (filter === "incorrect") return question.is_correct === false;
    if (filter === "unattempted") return question.is_correct === null;
    return true;
  });

  return (
    <div className="mx-auto max-w-3xl space-y-4 px-4 py-5">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs uppercase tracking-wide text-slate-400">{data.kind}</p>
          <h1 className="text-lg font-bold">{data.title}</h1>
        </div>
        <Link to="/app" className="text-xs font-semibold text-brand-600">
          Done
        </Link>
      </div>

      <div className="leather rounded-2xl border border-[#0a1730] p-4 text-white">
        <div className="grid grid-cols-3 gap-2 text-center">
          <div>
            <p className="display-numeral text-3xl font-bold">{data.score}</p>
            <p className="text-xs text-brand-100">of {data.max_score}</p>
          </div>
          <div>
            <p className="display-numeral text-3xl font-bold">{data.accuracy}%</p>
            <p className="text-xs text-brand-100">accuracy</p>
          </div>
          <div>
            <p className="text-3xl font-bold tabular">{formatDuration(data.time_spent_seconds)}</p>
            <p className="text-xs text-brand-100">time</p>
          </div>
        </div>
        <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs">
          <div className="rounded-lg border border-white/10 bg-white/10 py-1.5">
            <p className="font-semibold">{data.correct_count}</p>correct
          </div>
          <div className="rounded-lg border border-white/10 bg-white/10 py-1.5">
            <p className="font-semibold">{data.incorrect_count}</p>incorrect
          </div>
          <div className="rounded-lg border border-white/10 bg-white/10 py-1.5">
            <p className="font-semibold">{data.unattempted_count}</p>skipped
          </div>
        </div>
      </div>

      {!data.release_solutions ? (
        <Card>
          <p className="text-sm text-slate-600">
            Solutions for this test have not been released yet. Your score and counts are final.
          </p>
        </Card>
      ) : null}

      <div className="flex gap-1.5 overflow-x-auto thin-scroll">
        {(["all", "correct", "incorrect", "unattempted"] as const).map((value) => (
          <button
            key={value}
            onClick={() => setFilter(value)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize ${
              filter === value ? "bg-brand-600 text-white" : "bg-white text-slate-600 border border-slate-200"
            }`}
          >
            {value}
          </button>
        ))}
      </div>

      <div className="space-y-3">
        {questions.map((question: any, questionIndex: number) => (
          <Card key={question.id}>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400">Q{question.position}</span>
              {question.is_correct === true ? (
                <Badge tone="green">Correct</Badge>
              ) : question.is_correct === false ? (
                <Badge tone="red">Incorrect</Badge>
              ) : (
                <Badge tone="slate">Skipped</Badge>
              )}
            </div>
            <p className="text-sm leading-relaxed text-slate-800">{question.stem}</p>
            <div className="mt-2 space-y-1.5">
              {question.options.map((option: any) => {
                const isCorrect = (question.correct_keys || []).includes(option.key);
                const isSelected = (question.selected || []).includes(option.key);
                return (
                  <div
                    key={option.key}
                    className={`flex items-start gap-2 rounded-lg border px-2.5 py-1.5 text-xs ${
                      isCorrect
                        ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                        : isSelected
                          ? "border-rose-300 bg-rose-50 text-rose-800"
                          : "border-slate-100 text-slate-600"
                    }`}
                  >
                    <span className="font-bold">{option.key}</span>
                    <span>{option.text}</span>
                    {isSelected ? <span className="ml-auto text-[10px] uppercase">your answer</span> : null}
                  </div>
                );
              })}
            </div>
            {question.explanation ? (
              <p className="mt-2 rounded-lg bg-slate-50 p-2.5 text-xs leading-relaxed text-slate-600">
                <span className="font-semibold">Explanation: </span>
                {question.explanation}
              </p>
            ) : null}
            <div className="mt-2 flex items-center justify-between text-[11px] text-slate-400">
              <span>{question.source_title || "Rayno Learn"}</span>
              <span>{formatDuration(question.time_spent_seconds || 0)}</span>
            </div>
            {question.is_correct !== null ? <RatingRow questionId={question.id} /> : null}
          </Card>
        ))}
      </div>

      <div className="flex gap-2 pb-6">
        <Link to="/app/practice" className="btn-primary flex-1">
          Practice again
        </Link>
        <Link to="/app/analytics" className="btn-secondary flex-1">
          View analytics
        </Link>
      </div>
    </div>
  );
}
