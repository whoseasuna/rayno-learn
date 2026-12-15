import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { Badge, Button, Card, ErrorBox, Select, useFetch } from "../ui";

export default function PracticeSetup() {
  const navigate = useNavigate();
  const { data, error, loading } = useFetch<any>(() => api.get("/subjects"));
  const [subjectId, setSubjectId] = useState<string>("");
  const [chapterIds, setChapterIds] = useState<string[]>([]);
  const [count, setCount] = useState(10);
  const [difficulty, setDifficulty] = useState("");
  const [timed, setTimed] = useState("");
  const [revision, setRevision] = useState(false);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState("");

  if (loading) return <div className="h-40 animate-pulse rounded-2xl bg-slate-200" />;
  if (error) return <ErrorBox message={error} />;

  const subjects: any[] = data?.subjects || [];
  const subject = subjects.find((item) => item.id === subjectId);
  const totalAvailable = chapterIds.length
    ? subject?.chapters.filter((chapter: any) => chapterIds.includes(chapter.id)).reduce(
        (sum: number, chapter: any) => sum + chapter.question_count,
        0
      )
    : subject?.question_count || 0;

  const start = async () => {
    setStarting(true);
    setStartError("");
    try {
      const response = await api.post<any>("/practice/sessions", {
        subject_id: subjectId || null,
        chapter_ids: chapterIds,
        count,
        difficulty: difficulty || null,
        timed_minutes: timed ? Number(timed) : null,
        revision_only: revision,
      });
      navigate(`/app/session/${response.id}`);
    } catch (err) {
      setStartError((err as Error).message);
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold">Start practice</h1>
        <p className="text-sm text-slate-500">Pick a subject and chapters. Answers are saved automatically.</p>
      </div>

      <Card className="space-y-4">
        <div>
          <span className="label">Subject</span>
          <div className="flex flex-wrap gap-2">
            {subjects.map((item) => (
              <button
                key={item.id}
                onClick={() => {
                  setSubjectId(item.id === subjectId ? "" : item.id);
                  setChapterIds([]);
                }}
                className={`rounded-xl border px-3 py-2 text-sm font-medium ${
                  item.id === subjectId
                    ? "border-brand-500 bg-brand-50 text-brand-700"
                    : "border-slate-200 bg-white text-slate-600"
                }`}
              >
                {item.name}
                <span className="ml-1.5 text-[11px] text-slate-400">{item.question_count}</span>
              </button>
            ))}
          </div>
        </div>

        {subject ? (
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <span className="label mb-0">Chapters</span>
              <button
                className="text-xs font-semibold text-brand-600"
                onClick={() => setChapterIds(chapterIds.length === subject.chapters.length ? [] : subject.chapters.map((c: any) => c.id))}
              >
                {chapterIds.length === subject.chapters.length ? "Clear all" : "Select all"}
              </button>
            </div>
            <div className="flex flex-wrap gap-2">
              {subject.chapters.map((chapter: any) => (
                <button
                  key={chapter.id}
                  disabled={chapter.question_count === 0}
                  onClick={() =>
                    setChapterIds((current) =>
                      current.includes(chapter.id) ? current.filter((id) => id !== chapter.id) : [...current, chapter.id]
                    )
                  }
                  className={`rounded-lg border px-2.5 py-1.5 text-xs ${
                    chapterIds.includes(chapter.id)
                      ? "border-brand-400 bg-brand-50 text-brand-700"
                      : chapter.question_count === 0
                        ? "border-slate-100 bg-slate-50 text-slate-300"
                        : "border-slate-200 text-slate-600"
                  }`}
                >
                  {chapter.name}
                  <span className="ml-1 text-[10px] text-slate-400">{chapter.question_count}</span>
                </button>
              ))}
            </div>
          </div>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <span className="label">Questions: {count}</span>
            <input
              type="range"
              min={5}
              max={45}
              step={5}
              value={count}
              onChange={(event) => setCount(Number(event.target.value))}
              className="w-full accent-brand-600"
            />
            <p className="text-[11px] text-slate-400">{totalAvailable} available</p>
          </div>
          <Select label="Difficulty" value={difficulty} onChange={(event) => setDifficulty(event.target.value)}>
            <option value="">Any</option>
            <option value="easy">Easy</option>
            <option value="medium">Medium</option>
            <option value="hard">Hard</option>
          </Select>
          <Select label="Timer" value={timed} onChange={(event) => setTimed(event.target.value)}>
            <option value="">No timer</option>
            <option value="10">10 minutes</option>
            <option value="20">20 minutes</option>
            <option value="30">30 minutes</option>
            <option value="45">45 minutes</option>
          </Select>
        </div>

        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={revision} onChange={(event) => setRevision(event.target.checked)} />
          Revision mode (only questions you previously answered incorrectly)
          <Badge tone="amber">Premium</Badge>
        </label>

        {startError ? <ErrorBox message={startError} /> : null}

        <Button onClick={start} loading={starting} className="w-full">
          Start practice
        </Button>
      </Card>
    </div>
  );
}
