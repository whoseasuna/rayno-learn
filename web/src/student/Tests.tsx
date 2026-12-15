import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { Badge, Button, Card, EmptyState, ErrorBox, useFetch, useToast, Toast } from "../ui";

export default function TestsPage() {
  const navigate = useNavigate();
  const { data, error, loading, reload } = useFetch<any>(() => api.get("/tests"));
  const [busy, setBusy] = useState<string | null>(null);
  const { toast, show } = useToast();

  if (loading) return <div className="h-40 animate-pulse rounded-2xl bg-slate-200" />;
  if (error) return <ErrorBox message={error} />;

  const start = async (testId: string) => {
    setBusy(testId);
    try {
      const attempt = await api.post<any>(`/tests/${testId}/start`);
      navigate(`/app/session/${attempt.id}`);
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold">Test series</h1>
        <p className="text-sm text-slate-500">Timed tests with server-enforced limits and NEET-style marking.</p>
      </div>

      {data.tests.length === 0 ? (
        <EmptyState title="No tests published yet" body="Your admins will add chapter tests and full mocks soon." />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {data.tests.map((test: any) => (
            <Card key={test.id} className="flex flex-col">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-slate-800">{test.title}</h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {test.question_count} questions · {test.duration_minutes} min
                  </p>
                </div>
                {test.requires_upgrade ? <Badge tone="amber">Premium</Badge> : <Badge tone="green">Included</Badge>}
              </div>
              {test.description ? <p className="mt-2 text-xs text-slate-500">{test.description}</p> : null}
              <div className="mt-3 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
                <span className="rounded bg-slate-100 px-2 py-0.5">+{test.correct_marks} correct</span>
                <span className="rounded bg-slate-100 px-2 py-0.5">−{test.negative_marks} wrong</span>
                <span className="rounded bg-slate-100 px-2 py-0.5">
                  {test.attempts_used}/{test.attempt_limit} attempts used
                </span>
              </div>
              <div className="mt-4 flex gap-2">
                {test.in_progress_attempt_id ? (
                  <Button className="flex-1" onClick={() => navigate(`/app/session/${test.in_progress_attempt_id}`)}>
                    Resume
                  </Button>
                ) : (
                  <Button
                    className="flex-1"
                    loading={busy === test.id}
                    disabled={test.requires_upgrade || test.attempts_used >= test.attempt_limit}
                    onClick={() => start(test.id)}
                  >
                    {test.attempts_used >= test.attempt_limit ? "Attempt limit reached" : "Start test"}
                  </Button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
      <button onClick={reload} className="text-xs text-slate-400 underline">
        Refresh
      </button>
    </div>
  );
}
