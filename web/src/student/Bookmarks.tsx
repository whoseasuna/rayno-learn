import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { Badge, Button, Card, EmptyState, useFetch, useToast, Toast } from "../ui";

export default function BookmarksPage() {
  const { data, error, loading, reload } = useFetch<any>(() => api.get("/bookmarks"));
  const navigate = useNavigate();
  const { toast, show } = useToast();
  const [starting, setStarting] = useState(false);

  const startRevision = async () => {
    setStarting(true);
    try {
      const attempt = await api.post<any>("/practice/sessions", { count: 10, include_bookmarked: true });
      navigate(`/app/session/${attempt.id}`);
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-xl font-bold">Bookmarks</h1>
          <p className="text-sm text-slate-500">Saved questions for revision.</p>
        </div>
        <Button variant="secondary" onClick={startRevision} loading={starting}>
          Revise saved
        </Button>
      </div>

      {error ? <div className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</div> : null}

      {loading && !data ? (
        <div className="h-40 animate-pulse rounded-2xl bg-slate-200" />
      ) : data?.questions.length ? (
        <div className="space-y-3">
          {data.questions.map((question: any) => (
            <Card key={question.id}>
              <div className="flex items-start justify-between gap-3">
                <p className="text-sm text-slate-800">{question.stem}</p>
                <button
                  className="text-xs text-rose-500"
                  onClick={async () => {
                    await api.del(`/questions/${question.id}/bookmark`);
                    reload();
                  }}
                >
                  Remove
                </button>
              </div>
              <div className="mt-2 space-y-1">
                {question.options.map((option: any) => (
                  <p key={option.key} className="text-xs text-slate-500">
                    <span className="font-semibold">{option.key}.</span> {option.text}
                  </p>
                ))}
              </div>
              <div className="mt-2 flex gap-1.5">
                <Badge tone="slate">{question.difficulty}</Badge>
                {question.is_demo ? <Badge tone="amber">demo</Badge> : null}
              </div>
            </Card>
          ))}
        </div>
      ) : (
        <EmptyState
          title="No bookmarks yet"
          body="Tap the bookmark icon while reviewing questions to save them here."
          action={<Button onClick={() => navigate("/app/practice")}>Start practice</Button>}
        />
      )}

      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}
