import React, { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, formatSeconds } from "../api";
import { Badge, Button, Modal, Spinner, Toast, useToast } from "../ui";

type Question = {
  id: string;
  position: number;
  stem: string;
  options: { key: string; text: string }[];
  difficulty: string;
  selected: string[];
  marked_for_review: boolean;
};

export default function SessionScreen() {
  const { attemptId } = useParams();
  const navigate = useNavigate();
  const { toast, show } = useToast();

  const [attempt, setAttempt] = useState<any>(null);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [index, setIndex] = useState(0);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const lastTick = useRef(Date.now());

  useEffect(() => {
    let active = true;
    api
      .get<any>(`/attempts/${attemptId}`)
      .then((data) => {
        if (!active) return;
        if (data.status === "submitted") {
          navigate(`/app/result/${attemptId}`, { replace: true });
          return;
        }
        setAttempt(data);
        setQuestions(data.questions);
        setRemaining(data.remaining_seconds);
        lastTick.current = Date.now();
      })
      .catch((err: Error) => setError(err.message));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attemptId]);

  // Local countdown; the server is still the source of truth at submit time.
  useEffect(() => {
    if (remaining == null) return;
    const timer = setInterval(() => {
      setRemaining((value) => (value == null ? null : Math.max(0, value - 1)));
    }, 1000);
    return () => clearInterval(timer);
  }, [remaining == null]);

  useEffect(() => {
    if (remaining === 0 && !submitting && attempt) {
      show("Time is up — submitting", "red");
      submit(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [remaining]);

  const current = questions[index];

  const save = async (questionId: string, selected: string[], marked: boolean) => {
    const spent = Math.round((Date.now() - lastTick.current) / 1000);
    lastTick.current = Date.now();
    setSaving(true);
    try {
      await api.post(`/attempts/${attemptId}/answers`, {
        question_id: questionId,
        selected,
        marked_for_review: marked,
        time_spent_seconds: Math.min(Math.max(spent, 1), 600),
      });
    } catch (err) {
      const message = (err as Error).message;
      if (message.toLowerCase().includes("time")) {
        show("Attempt expired", "red");
      } else {
        show(message, "red");
      }
    } finally {
      setSaving(false);
    }
  };

  const choose = (key: string) => {
    if (!current) return;
    const nextSelected = current.selected.includes(key) ? [] : [key];
    setQuestions((items) =>
      items.map((item) => (item.id === current.id ? { ...item, selected: nextSelected } : item))
    );
    save(current.id, nextSelected, current.marked_for_review);
  };

  const toggleMark = () => {
    if (!current) return;
    const marked = !current.marked_for_review;
    setQuestions((items) => items.map((item) => (item.id === current.id ? { ...item, marked_for_review: marked } : item)));
    save(current.id, current.selected, marked);
  };

  const clear = () => {
    if (!current) return;
    setQuestions((items) => items.map((item) => (item.id === current.id ? { ...item, selected: [] } : item)));
    save(current.id, [], current.marked_for_review);
  };

  const submit = async (auto = false) => {
    setSubmitting(true);
    setConfirmOpen(false);
    try {
      await api.post(`/attempts/${attemptId}/submit`);
      navigate(`/app/result/${attemptId}`, { replace: true });
    } catch (err) {
      show((err as Error).message, "red");
      if (!auto) setSubmitting(false);
    }
  };

  const answeredCount = useMemo(() => questions.filter((q) => q.selected.length > 0).length, [questions]);
  const markedCount = useMemo(() => questions.filter((q) => q.marked_for_review).length, [questions]);

  if (error) {
    return (
      <div className="mx-auto max-w-lg p-6">
        <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>
        <Button className="mt-3" variant="secondary" onClick={() => navigate("/app")}>
          Back to dashboard
        </Button>
      </div>
    );
  }

  if (!attempt || !current) {
    return (
      <div className="flex min-h-screen items-center justify-center gap-2 text-slate-500">
        <Spinner /> Loading session…
      </div>
    );
  }

  const isTest = attempt.kind === "test";

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="sticky top-0 z-20 border-b border-[#d8c8aa] bg-[linear-gradient(180deg,#fffdf7_0%,#f5edda_100%)] shadow-[0_6px_16px_-14px_rgba(72,52,22,.9)]">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-3">
          <div>
            <p className="text-xs text-slate-400">{attempt.title}</p>
            <p className="text-sm font-semibold">
              Question {current.position} of {questions.length}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {remaining != null ? (
              <span
                className={`rounded-lg px-2.5 py-1 text-sm font-bold tabular ${
                  remaining < 60 ? "bg-rose-50 text-rose-600" : "bg-slate-100 text-slate-700"
                }`}
              >
                {formatSeconds(remaining)}
              </span>
            ) : (
              <Badge tone="slate">Untimed</Badge>
            )}
            <span className="text-[11px] text-slate-400">{saving ? "Saving…" : "Saved"}</span>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-4">
        <div className="card p-4">
          <div className="mb-3 flex items-center gap-2">
            <Badge tone="brand">{current.difficulty}</Badge>
            {current.marked_for_review ? <Badge tone="amber">Marked</Badge> : null}
          </div>
          <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-slate-800">{current.stem}</p>

          <div className="mt-4 space-y-2">
            {current.options.map((option) => {
              const active = current.selected.includes(option.key);
              return (
                <button
                  key={option.key}
                  onClick={() => choose(option.key)}
                  className={`flex w-full items-start gap-3 rounded-xl border p-3 text-left transition ${
                    active ? "border-brand-500 bg-brand-50" : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <span
                    className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                      active ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {option.key}
                  </span>
                  <span className="text-sm text-slate-700">{option.text}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="mt-4">
          <div className="mb-1.5 flex items-center justify-between text-[11px] text-slate-500">
            <span>{answeredCount} answered · {markedCount} marked</span>
            <span>{questions.length} total</span>
          </div>
          <div className="flex gap-1.5 overflow-x-auto thin-scroll pb-1">
            {questions.map((question, questionIndex) => {
              const state = question.selected.length
                ? "bg-emerald-500 text-white"
                : question.marked_for_review
                  ? "bg-amber-400 text-white"
                  : "bg-white text-slate-500 border border-slate-200";
              return (
                <button
                  key={question.id}
                  onClick={() => {
                    setIndex(questionIndex);
                    lastTick.current = Date.now();
                  }}
                  className={`h-8 w-8 shrink-0 rounded-lg text-xs font-semibold tabular ${state} ${
                    questionIndex === index ? "ring-2 ring-brand-500 ring-offset-1" : ""
                  }`}
                >
                  {question.position}
                </button>
              );
            })}
          </div>
        </div>
      </main>

      <footer className="tab-rail sticky bottom-0">
        <div className="mx-auto flex max-w-3xl items-center gap-2 px-4 py-3">
          <Button variant="secondary" disabled={index === 0} onClick={() => setIndex((value) => value - 1)}>
            Previous
          </Button>
          <Button variant="ghost" onClick={toggleMark} className="hidden sm:inline-flex">
            {current.marked_for_review ? "Unmark" : "Mark"}
          </Button>
          <Button variant="ghost" onClick={clear}>
            Clear
          </Button>
          <div className="flex-1" />
          {index < questions.length - 1 ? (
            <Button onClick={() => setIndex((value) => value + 1)}>Save & Next</Button>
          ) : (
            <Button onClick={() => setConfirmOpen(true)}>Submit</Button>
          )}
        </div>
      </footer>

      <Modal open={confirmOpen} onClose={() => setConfirmOpen(false)} title={isTest ? "Submit test?" : "Finish practice?"}>
        <p className="text-sm text-slate-600">
          {answeredCount} of {questions.length} answered. {markedCount ? `${markedCount} marked for review.` : ""} You
          cannot change answers after submitting.
        </p>
        <div className="mt-4 flex gap-2">
          <Button variant="secondary" className="flex-1" onClick={() => setConfirmOpen(false)}>
            Keep working
          </Button>
          <Button className="flex-1" loading={submitting} onClick={() => submit(false)}>
            Submit now
          </Button>
        </div>
      </Modal>

      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}
